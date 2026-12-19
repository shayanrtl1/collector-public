# main.py
import asyncio
import logging
import sys
import uuid
from datetime import datetime, timezone

from sqlalchemy import select, func

from src.scanner.dexscreener import DexScreenerScanner
from src.security.provider import SecurityDataProvider
from src.scanner.filters import SecurityFilters
from src.database.session import async_session, init_db
from src.database.repository import SignalRepository, JobRunRepository, normalize_address
from src.database.models import Signal
from src.re_evaluation.queue_manager import ReEvaluationQueueManager  # P1-B

# ==========================================================
# 🛡️ فیکس encoding ویندوز برای ایموجی‌ها / لاگ‌های UTF-8
# ==========================================================
for _stream in (sys.stdout, sys.stderr):
    try:
        if getattr(_stream, "encoding", None) and _stream.encoding.lower() != "utf-8":
            _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

logging.basicConfig(level=logging.INFO, format="%(levelname)s:%(name)s:%(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)
logger = logging.getLogger(__name__)

ALLOWED_CHAINS = {"solana", "bsc", "ethereum", "base", "arbitrum"}

# Base58 alphabet for Solana mint addresses.
# Important: Solana addresses are case-sensitive and must NOT contain 0, O, I, l.
BASE58_CHARS = set(
    "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
)


def is_valid_solana_mint(address: str) -> bool:
    """
    بررسی می‌کند آدرس یک mint معتبر سولانا باشد.
    این گارد از ذخیره شدن آدرس‌های lower-case شده و نامعتبر جلوگیری می‌کند.
    """
    if not address:
        return False
    if len(address) < 32 or len(address) > 44:
        return False
    return all(ch in BASE58_CHARS for ch in address)


def _field_value(snapshot: dict, name: str):
    """
    مقدار فیلد امنیتی را فقط وقتی برمی‌گرداند که برای hard filter قابل استفاده باشد.
    در غیر این صورت None می‌دهد تا صفر جعلی ثبت نشود.
    """
    field = snapshot.get(name)
    if field is None:
        return None
    if not getattr(field, "is_usable_for_hard_filter", False):
        return None
    return field.value


def _holder_count_value(snapshot: dict):
    field = snapshot.get("holder_count")
    if field is None:
        return None
    if not getattr(field, "is_usable_for_hard_filter", False):
        return None
    value = field.value
    if isinstance(value, dict):
        return value.get("holder_count")
    return value


def _holder_status_value(snapshot: dict):
    field = snapshot.get("holder_count")
    if field is None:
        return None
    status = getattr(field, "status", None)
    return status.value if status is not None else None


def _holder_source_value(snapshot: dict):
    field = snapshot.get("holder_count")
    if field is None:
        return None
    return getattr(field, "source", None)


def flatten_pair(pair: dict) -> dict:
    """تبدیل آبجکت pair دکس‌اسکرینر به ساختار تخت برای فیلترها"""
    info = pair.get("info") or {}
    txns_m5 = (pair.get("txns") or {}).get("m5") or {}
    txns_h1 = (pair.get("txns") or {}).get("h1") or {}

    return {
        "pairAddress": pair.get("pairAddress", ""),
        "dexId": pair.get("dexId"),
        "chainId": (pair.get("chainId") or "").lower(),
        "symbol": (pair.get("baseToken") or {}).get("symbol", "UNKNOWN"),
        # ✅ مهم‌ترین اصلاح: mint معتبر از پاسخ pair خوانده می‌شود، نه از URL
        "tokenAddress": (pair.get("baseToken") or {}).get("address", ""),
        "priceUsd": pair.get("priceUsd"),
        "liquidityUsd": (pair.get("liquidity") or {}).get("usd"),
        "fdv": pair.get("fdv"),
        "volume5m": (pair.get("volume") or {}).get("m5"),
        "volume1h": (pair.get("volume") or {}).get("h1"),
        "buys5m": txns_m5.get("buys"),
        "sells5m": txns_m5.get("sells"),
        "buys1h": txns_h1.get("buys"),
        "sells1h": txns_h1.get("sells"),
        "priceChange5m": (pair.get("priceChange") or {}).get("m5"),
        "priceChange1h": (pair.get("priceChange") or {}).get("h1"),
        "pairCreatedAt": pair.get("pairCreatedAt"),
        "socials": info.get("socials") or [],
        "websites": info.get("websites") or [],
    }


async def data_collection_phase():
    print("=== Starting coin_one Data Collection Batch (P1-A + P1-B) ===")

    async with async_session() as session:
        job_repo = JobRunRepository(session)
        signal_repo = SignalRepository(session)
        requeue_manager = ReEvaluationQueueManager(session)  # P1-B

        run_id = None
        discovered = processed = saved = failed = skipped = 0
        approved = rejected = unverified = 0
        requeued = 0  # P1-B
        invalid_mint = 0  # 🆕 گارد Base58
        final_status = "SUCCESS"
        err_code = err_msg = None

        try:
            run_id = await job_repo.start_job("scanner")
            await session.commit()

            # نگهبان ضدتکرار: توکن‌هایی که قبلاً تصمیم T0 برایشان ثبت شده
            existing = await session.execute(select(Signal.chain_id, Signal.token_address))
            # ✅ اصلاح: استفاده از normalize_address به‌جای lowercase خام
            known = {
                (chain, normalize_address(chain, address or ""))
                for chain, address in existing.all()
                if chain
            }

            scanner = DexScreenerScanner()
            security_provider = SecurityDataProvider()

            profiles = await scanner.get_latest_token_profiles()
            discovered = len(profiles)
            print(f"Fetched {discovered} raw profiles from DexScreener")

            for profile in profiles:
                url = profile.get("url", "") or ""
                parts = [p for p in url.split("/") if p]

                if len(parts) < 2:
                    skipped += 1
                    continue

                chain = parts[-2].lower()
                candidate_address = parts[-1]

                if chain not in ALLOWED_CHAINS:
                    skipped += 1
                    continue

                # ✅ اصلاح: چک اولیه با normalize_address (نه lowercase خام)
                if (chain, normalize_address(chain, candidate_address)) in known:
                    skipped += 1
                    continue

                try:
                    pairs = await scanner.get_token_pairs(candidate_address)
                    best_pair = scanner.select_best_pair(pairs) if pairs else None

                    if not best_pair:
                        skipped += 1
                        continue

                    flat = flatten_pair(best_pair)

                    # ✅ اصلاح حیاتی:
                    # آدرس نهایی را از baseToken.address پاسخ DexScreener می‌گیریم.
                    # این آدرس case صحیح دارد و برای Helius/Solana RPC معتبر است.
                    canonical_token_address = flat.get("tokenAddress") or candidate_address

                    # 🛡️ گارد Base58 فقط برای سولانا
                    if chain == "solana" and not is_valid_solana_mint(canonical_token_address):
                        invalid_mint += 1
                        skipped += 1
                        logger.warning(
                            f"⚠️ Invalid Solana mint skipped: {canonical_token_address[:24]}..."
                        )
                        continue

                    # ✅ اصلاح: چک نهایی با normalize_address (نه lowercase خام)
                    if (chain, normalize_address(chain, canonical_token_address)) in known:
                        skipped += 1
                        continue

                    # ✅ assessment امنیتی روی آدرس canonical انجام می‌شود
                    security_snapshot = await security_provider.assess_security(
                        chain,
                        canonical_token_address,
                        flat.get("pairAddress"),
                    )

                    status, reject_reasons, metadata = SecurityFilters.apply_filters(
                        flat,
                        security_snapshot,
                    )

                    processed += 1

                    if status == "APPROVED":
                        approved += 1
                        print(f"[APPROVED]   {flat['symbol']} ({chain.upper()})")
                    elif status == "UNVERIFIED":
                        unverified += 1
                        print(
                            f"[UNVERIFIED] {flat['symbol']} ({chain.upper()}) "
                            f"quality={metadata.get('data_quality_status')}"
                        )
                    else:
                        rejected += 1
                        print(
                            f"[REJECTED]   {flat['symbol']} ({chain.upper()}) "
                            f"-> {', '.join(reject_reasons)}"
                        )

                    feats = metadata.get("features") or {}

                    # 🆕 P1-B: ساخت decision_id و decision_at قبل از save
                    new_decision_id = uuid.uuid4()
                    now = datetime.now(timezone.utc)

                    # ✅ اصلاح: source_timestamp از DexScreener (نه now)
                    source_ts_raw = flat.get("pairCreatedAt")
                    source_timestamp = None
                    if source_ts_raw and isinstance(source_ts_raw, (int, float)) and source_ts_raw > 0:
                        try:
                            source_timestamp = datetime.fromtimestamp(source_ts_raw / 1000, tz=timezone.utc)
                        except (ValueError, OSError):
                            source_timestamp = None

                    signal_data = {
                        "chain_id": chain,
                        # ✅ ذخیره با آدرس canonical و معتبر
                        "token_address": canonical_token_address,
                        "pair_address": flat["pairAddress"],
                        "dex_id": flat.get("dexId"),
                        "symbol": flat["symbol"],
                        "source_timestamp": source_timestamp,  # ✅ از DexScreener
                        "observed_at": now,
                        "decision_id": new_decision_id,
                        "decision_at": now,
                        "pair_age_minutes": metadata.get("pair_age_minutes"),
                        "price_usd_t0": feats.get("price_usd"),
                        "liquidity_usd_t0": feats.get("tvl"),
                        "fdv_usd_t0": flat.get("fdv"),
                        "volume_5m_t0": flat.get("volume5m"),
                        "volume_1h_t0": flat.get("volume1h"),
                        "txns_5m_buys_t0": flat.get("buys5m"),
                        "txns_5m_sells_t0": flat.get("sells5m"),
                        "txns_1h_buys_t0": flat.get("buys1h"),
                        "txns_1h_sells_t0": flat.get("sells1h"),
                        "price_change_5m_t0": flat.get("priceChange5m"),
                        "price_change_1h_t0": flat.get("priceChange1h"),

                        # ✅ خواندن null-safe داده‌های امنیتی
                        "is_honeypot": _field_value(security_snapshot, "is_honeypot"),
                        "buy_tax": _field_value(security_snapshot, "buy_tax"),
                        "sell_tax": _field_value(security_snapshot, "sell_tax"),
                        "holder_count": _holder_count_value(security_snapshot),
                        "top10_holders_pct": _field_value(security_snapshot, "top10_holders_pct"),

                        "holder_data_status": _holder_status_value(security_snapshot),
                        "holder_data_source": _holder_source_value(security_snapshot),
                        "data_quality_status": metadata.get("data_quality_status"),
                        "evaluation_stage": "T0",
                        "features_vector": feats,
                        "reject_reasons": reject_reasons,
                        "status": status,
                    }

                    # ✅ اصلاح: Atomic transaction — save_signal و enqueue در یک commit
                    saved_signal = await signal_repo.save_signal(signal_data)
                    
                    if saved_signal is None:
                        # تکراری بود - صرف‌نظر شد
                        logger.info(f"⏭️ Duplicate T0 decision for {flat['symbol']} skipped")
                        skipped += 1
                        continue

                    saved += 1
                    known.add((chain, normalize_address(chain, canonical_token_address)))

                    # 🆕 P1-B: اگر فقط PAIR_TOO_NEW بود، به صف ارزیابی مجدد اضافه کن
                    if status == "REJECTED":
                        was_enqueued = await requeue_manager.enqueue_if_eligible(
                            decision_id=saved_signal.decision_id,  # ✅ استفاده از decision_id واقعی ذخیره‌شده
                            reject_reasons=saved_signal.reject_reasons,
                            decision_at=saved_signal.decision_at,
                        )
                        if was_enqueued:
                            requeued += 1
                    
                    # ✅ اصلاح: یک commit برای همه عملیات (atomic)
                    await session.commit()

                except Exception as e:
                    failed += 1
                    logger.error(f"Token processing error {candidate_address[:16]}: {e}")
                    await session.rollback()
                    continue

                await asyncio.sleep(0.5)

            total = (
                await session.execute(select(func.count()).select_from(Signal))
            ).scalar() or 0

            print("=" * 46)
            print("BATCH SUMMARY:")
            print(f"  Skipped (out of universe / known / no pair): {skipped}")
            print(f"  Invalid Solana mints skipped: {invalid_mint}")
            print(f"  Approved: {approved} | Unverified: {unverified} | Rejected: {rejected}")
            print(f"  Saved this batch: {saved} | Failed: {failed}")
            print(f"  📥 Re-queued for T+10/T+30: {requeued}")
            print(f"  TOTAL IN DATABASE: {total}")

            if total >= 1000:
                print("MILESTONE: 1000+ tokens collected!")

            if failed:
                final_status = "PARTIAL"

        except Exception as e:
            logger.error(f"Critical batch error: {e}")
            final_status = "FAILED"
            err_code = type(e).__name__
            err_msg = str(e)[:500]
            await session.rollback()

        if run_id:
            await job_repo.finish_job(
                run_id,
                status=final_status,
                discovered_count=discovered,
                processed_count=processed,
                saved_count=saved,
                failed_count=failed,
                skipped_count=skipped,
                error_code=err_code,
                error_summary=err_msg,
            )
            await session.commit()

    print("=== Batch Completed ===")


async def main():
    await init_db()
    await data_collection_phase()


if __name__ == "__main__":
    asyncio.run(main())