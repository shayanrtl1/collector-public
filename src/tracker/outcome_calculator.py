# src/tracker/outcome_calculator.py
import logging
import math
from datetime import datetime, timedelta, timezone
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.database.models import Signal, PriceTick, Outcome

logger = logging.getLogger(__name__)

SAMPLING_INTERVAL_MINUTES = 10
HORIZON_MINUTES = 2880
MAX_EXPECTED_TICKS = HORIZON_MINUTES // SAMPLING_INTERVAL_MINUTES
ACTIVE_WINDOW_HOURS = 49  # فقط تصمیم‌های داخل پنجره زنده رصد


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


class OutcomeCalculator:
    def __init__(self, session: AsyncSession):
        self.session = session

    @staticmethod
    def _slot_key(dt: datetime) -> datetime:
        dt = dt.replace(second=0, microsecond=0)
        return dt.replace(minute=(dt.minute // SAMPLING_INTERVAL_MINUTES) * SAMPLING_INTERVAL_MINUTES)

    async def calculate_outcomes(self):
        now = datetime.now(timezone.utc)
        cutoff = now - timedelta(hours=ACTIVE_WINDOW_HOURS)

        # ۱) فقط سیگنال‌های زنده داخل پنجره
        sig_stmt = select(Signal).where(
            Signal.status.in_(['APPROVED', 'REJECTED', 'UNVERIFIED']),
            Signal.token_id.isnot(None),
            Signal.price_usd_t0.isnot(None),
            Signal.price_usd_t0 > 0,
            Signal.decision_at >= cutoff,
        )
        signals = (await self.session.execute(sig_stmt)).scalars().all()
        if not signals:
            logger.info("✅ Outcomes v0.5: no active signals in window")
            return

        # ۲) یک کوئری برای همه تیک‌های مرتبط
        ids = [s.token_id for s in signals]
        tick_stmt = select(
            PriceTick.token_id, PriceTick.observed_at, PriceTick.price_usd, PriceTick.source
        ).where(
            PriceTick.token_id.in_(ids),
            PriceTick.observation_status == 'OK',
            PriceTick.price_usd.isnot(None),
            PriceTick.observed_at >= cutoff,
            PriceTick.observed_at <= now,
        ).order_by(PriceTick.observed_at)
        ticks = (await self.session.execute(tick_stmt)).all()

        ticks_by_token = {}
        for t in ticks:
            ticks_by_token.setdefault(t.token_id, []).append(t)

        # ۳) محاسبه در حافظه
        rows = []
        provisional = final = skipped_no_ticks = skipped_invalid_price = 0
        for sig in signals:
            # ✅ Guard: اعتبارسنجی price_usd_t0 (جلوگیری از outlier مثل ROUTR)
            if not math.isfinite(sig.price_usd_t0) or sig.price_usd_t0 < 1e-20:
                logger.warning(f"⚠️ Invalid entry price for {sig.symbol}: {sig.price_usd_t0}")
                skipped_invalid_price += 1
                continue

            decision_at = _aware(sig.decision_at)
            horizon_end = decision_at + timedelta(minutes=HORIZON_MINUTES)
            eval_end = min(now, horizon_end)
            expected = min(
                int((eval_end - decision_at).total_seconds() // 60 // SAMPLING_INTERVAL_MINUTES),
                MAX_EXPECTED_TICKS,
            )

            in_window = [
                t for t in ticks_by_token.get(sig.token_id, [])
                if decision_at <= _aware(t.observed_at) <= horizon_end
            ]
            if not in_window:
                skipped_no_ticks += 1
                continue

            mfe = 0.0
            mae = 0.0
            slots = set()
            sources = set()
            for t in in_window:
                # ✅ Guard: اعتبارسنجی price تیک (جلوگیری از NaN/Infinity)
                if not math.isfinite(t.price_usd) or t.price_usd <= 0:
                    continue

                ch = ((t.price_usd - sig.price_usd_t0) / sig.price_usd_t0) * 100
                
                # ✅ Guard: اگر change غیرمنطقی است، skip کن
                if not math.isfinite(ch):
                    logger.warning(f"⚠️ Non-finite change for {sig.symbol}: price={t.price_usd}, entry={sig.price_usd_t0}")
                    continue
                
                if ch > mfe:
                    mfe = ch
                if ch < mae:
                    mae = ch
                slots.add(self._slot_key(_aware(t.observed_at)))
                sources.add(t.source)

            observed = len(slots)
            coverage = observed / expected if expected > 0 else None
            horizon_reached = now >= horizon_end
            status = 'FINAL' if horizon_reached else 'PROVISIONAL'
            if horizon_reached:
                final += 1
            else:
                provisional += 1

            if sources == {'dexscreener_batch_v1'}:
                quality = 'MEASURED'
            elif 'dexscreener_batch_v1' in sources:
                quality = 'PARTIAL_RETRO'
            else:
                quality = 'RETRO_ESTIMATE'

            rows.append(dict(
                decision_id=sig.decision_id,
                horizon_minutes=HORIZON_MINUTES,
                outcome_status=status,
                entry_reference_price=sig.price_usd_t0,
                sampled_mfe_pct=mfe,
                sampled_mae_pct=mae,
                expected_ticks=expected,
                observed_ticks=observed,
                coverage_ratio=coverage,
                coverage_quality=quality,
                calculation_version='v0.5',
                calculated_at=now,
            ))

        # ۴) یک Upsert دسته‌ای برای همه ردیف‌ها
        if rows:
            stmt = pg_insert(Outcome).values(rows)
            stmt = stmt.on_conflict_do_update(
                constraint='uq_outcome_decision_horizon',
                set_={
                    'outcome_status': stmt.excluded.outcome_status,
                    'entry_reference_price': stmt.excluded.entry_reference_price,
                    'sampled_mfe_pct': stmt.excluded.sampled_mfe_pct,
                    'sampled_mae_pct': stmt.excluded.sampled_mae_pct,
                    'expected_ticks': stmt.excluded.expected_ticks,
                    'observed_ticks': stmt.excluded.observed_ticks,
                    'coverage_ratio': stmt.excluded.coverage_ratio,
                    'coverage_quality': stmt.excluded.coverage_quality,
                    'calculation_version': stmt.excluded.calculation_version,
                    'calculated_at': stmt.excluded.calculated_at,
                },
            )
            await self.session.execute(stmt)

        await self.session.commit()
        logger.info(
            f"✅ Outcomes v0.5: updated={len(rows)} "
            f"(provisional={provisional}, final={final}), "
            f"skipped_no_ticks={skipped_no_ticks}, "
            f"skipped_invalid_price={skipped_invalid_price}, "
            f"ticks_fetched={len(ticks)}"
        )