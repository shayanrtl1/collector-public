# src/database/repository.py
import logging
import uuid
import re
from datetime import datetime
from typing import Optional
from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession
from src.database.models import Signal, Token, Pair, JobRun

logger = logging.getLogger(__name__)

# ==========================================
# توابع کمکی برای Idempotency
# ==========================================
EVM_CHAINS = {
    "ethereum", "eth", "bsc", "binance", "bnb", "base", "polygon",
    "arbitrum", "optimism", "avalanche", "fantom", "cronos", "linea", "zksync",
}

def normalize_chain(chain: str) -> str:
    return (chain or "").strip().lower()

def normalize_address(chain: str, address: str) -> str:
    if address is None: return ""
    addr = str(address).strip()
    c = normalize_chain(chain)
    # EVM addresses are case-insensitive, Solana/Base58 are case-sensitive
    if c in EVM_CHAINS:
        return addr.lower()
    return addr

def make_t0_idempotency_key(chain: str, token_address: str, pair_address: str) -> str:
    c = normalize_chain(chain)
    token = normalize_address(c, token_address)
    pair = normalize_address(c, pair_address)
    return f"T0:{c}:{token}:{pair}"

def make_reevaluation_idempotency_key(evaluation_stage: str, parent_decision_id: uuid.UUID | str) -> str:
    stage = (evaluation_stage or "").strip().upper()
    if stage not in {"T10", "T30"}:
        raise ValueError(f"Unsupported re-evaluation stage: {evaluation_stage}")
    
    parent = str(parent_decision_id) if isinstance(parent_decision_id, uuid.UUID) else str(parent_decision_id).strip()
    if not parent:
        raise ValueError("parent_decision_id is required for re-evaluation idempotency key")
        
    return f"{stage}:{parent}"

def extract_reject_reason_codes(reject_reasons: Optional[list]) -> list[str]:
    """Converts ["LOW_TVL_($2133)", "HEAVY_DUMP_1H_(-99%)"] to ["LOW_TVL", "HEAVY_DUMP_1H"]"""
    if not reject_reasons: return []
    codes = []
    seen = set()
    for reason in reject_reasons:
        if reason is None: continue
        reason_str = str(reason).strip()
        if not reason_str: continue
        code = re.sub(r"_\(.*$", "", reason_str).strip()
        if code and code not in seen:
            seen.add(code)
            codes.append(code)
    return codes

# ==========================================
# کلاس Repository
# ==========================================
class SignalRepository:
    def __init__(self, session: AsyncSession):
        self.session = session
    
    async def resolve_token(self, chain: str, token_address: str):
        stmt = select(Token).where(
            Token.chain == chain,
            Token.token_address == token_address
        )
        result = await self.session.execute(stmt)
        existing_token = result.scalar_one_or_none()
        
        if existing_token:
            return existing_token.token_id
        
        new_token = Token(
            chain=chain,
            token_address=token_address,
            first_seen_at=datetime.utcnow()
        )
        self.session.add(new_token)
        await self.session.flush()
        logger.info(f"🆕 New token identity created: {token_address[:12]}... on {chain}")
        return new_token.token_id
    
    async def resolve_pair(self, token_id: uuid.UUID, pair_address: str, dex_id: str = None):
        stmt = select(Pair).where(
            Pair.token_id == token_id,
            Pair.pair_address == pair_address
        )
        result = await self.session.execute(stmt)
        existing_pair = result.scalar_one_or_none()
        
        if existing_pair:
            return existing_pair.pair_id
        
        new_pair = Pair(
            token_id=token_id,
            pair_address=pair_address,
            dex_id=dex_id,
            first_seen_at=datetime.utcnow()
        )
        self.session.add(new_pair)
        await self.session.flush()
        return new_pair.pair_id
    
    async def save_signal(
        self,
        signal_data: dict,
        idempotency_key: str = None,
        parent_decision_id: uuid.UUID | str | None = None,
    ) -> Signal | None:
        """
        ذخیره سیگنال با Idempotency.
        اگر idempotency_key تکراری باشد، رکورد جدید ساخته نمی‌شود و None برمی‌گرداند.
        """
        token_id = await self.resolve_token(
            chain=signal_data['chain_id'],
            token_address=signal_data['token_address']
        )
        
        # Note: pair_id is resolved but not strictly needed for the insert if we rely on pair_address string,
        # but we keep it for referential integrity if needed later.
        await self.resolve_pair(
            token_id=token_id,
            pair_address=signal_data['pair_address'],
            dex_id=signal_data.get('dex_id')
        )

        evaluation_stage = signal_data.get('evaluation_stage') or 'T0'

        if idempotency_key is None:
            if evaluation_stage == 'T0':
                idempotency_key = make_t0_idempotency_key(
                    chain=signal_data['chain_id'],
                    token_address=signal_data['token_address'],
                    pair_address=signal_data['pair_address'],
                )
            elif parent_decision_id is not None:
                idempotency_key = make_reevaluation_idempotency_key(
                    evaluation_stage=evaluation_stage,
                    parent_decision_id=parent_decision_id,
                )
            else:
                raise ValueError("For non-T0 signals, either idempotency_key or parent_decision_id must be provided.")

        reject_reasons = signal_data.get('reject_reasons')
        reject_reason_codes = signal_data.get('reject_reason_codes')
        if reject_reason_codes is None:
            reject_reason_codes = extract_reject_reason_codes(reject_reasons)

        decision_id = signal_data.get('decision_id') or uuid.uuid4()
        decision_at = signal_data.get('decision_at') or signal_data.get('observed_at') or datetime.utcnow()
        observed_at = signal_data.get('observed_at') or datetime.utcnow()

        values = {
            "token_id": token_id,
            "decision_id": decision_id,
            "decision_at": decision_at,
            "token_address": signal_data['token_address'],
            "chain_id": signal_data['chain_id'],
            "pair_address": signal_data['pair_address'],
            "symbol": signal_data.get('symbol'),
            "source_timestamp": signal_data.get('source_timestamp'),
            "observed_at": observed_at,
            "pair_age_minutes": signal_data.get('pair_age_minutes'),
            "price_usd_t0": signal_data.get('price_usd_t0'),
            "liquidity_usd_t0": signal_data.get('liquidity_usd_t0'),
            "fdv_usd_t0": signal_data.get('fdv_usd_t0'),
            "volume_5m_t0": signal_data.get('volume_5m_t0'),
            "volume_1h_t0": signal_data.get('volume_1h_t0'),
            "txns_5m_buys_t0": signal_data.get('txns_5m_buys_t0'),
            "txns_5m_sells_t0": signal_data.get('txns_5m_sells_t0'),
            "txns_1h_buys_t0": signal_data.get('txns_1h_buys_t0'),
            "txns_1h_sells_t0": signal_data.get('txns_1h_sells_t0'),
            "price_change_5m_t0": signal_data.get('price_change_5m_t0'),
            "price_change_1h_t0": signal_data.get('price_change_1h_t0'),
            "is_honeypot": signal_data.get('is_honeypot'),
            "buy_tax": signal_data.get('buy_tax'),
            "sell_tax": signal_data.get('sell_tax'),
            "holder_count": signal_data.get('holder_count'),
            "top10_holders_pct": signal_data.get('top10_holders_pct'),
            "holder_data_status": signal_data.get('holder_data_status'),
            "holder_data_source": signal_data.get('holder_data_source'),
            "data_quality_status": signal_data.get('data_quality_status'),
            "evaluation_stage": evaluation_stage,
            "features_vector": signal_data.get('features_vector'),
            "reject_reasons": reject_reasons,
            "reject_reason_codes": reject_reason_codes,
            "status": signal_data.get('status', 'UNVERIFIED'),
            "idempotency_key": idempotency_key,
            "parent_decision_id": parent_decision_id,
            "pipeline_version": signal_data.get('pipeline_version', "v0.2"),
            "schema_version": signal_data.get('schema_version', "v0.2"),
            "strategy_version": signal_data.get('strategy_version', "v0.1"),
            "feature_version": signal_data.get('feature_version', "v0.1"),
        }

        # 🛡️ استفاده از ON CONFLICT DO NOTHING برای جلوگیری از تکرار
        stmt = (
            pg_insert(Signal)
            .values(**values)
            .on_conflict_do_nothing(index_elements=['idempotency_key'])
            .returning(Signal.id)
        )

        result = await self.session.execute(stmt)
        inserted_id = result.scalar_one_or_none()

        if inserted_id is None:
            logger.info(f"⏭️ Duplicate decision skipped: {idempotency_key}")
            return None

        await self.session.flush()
        signal = await self.session.get(Signal, inserted_id)
        logger.info(f"✅ Saved signal: {signal_data.get('symbol')} ({signal_data.get('status')}) stage={evaluation_stage}")
        return signal


class JobRunRepository:
    def __init__(self, session: AsyncSession):
        self.session = session
    
    async def start_job(self, job_name: str):
        job_run = JobRun(
            job_name=job_name,
            started_at=datetime.utcnow(),
            status="RUNNING",
            pipeline_version="v0.2"
        )
        self.session.add(job_run)
        await self.session.flush()
        return str(job_run.run_id)
    
    async def finish_job(self, run_id: str, status: str, **kwargs):
        """پایان job و ثبت نتایج"""
        stmt = update(JobRun).where(JobRun.run_id == run_id).values(
            finished_at=datetime.utcnow(),
            status=status,
            discovered_count=kwargs.get('discovered_count', 0),
            processed_count=kwargs.get('processed_count', 0),
            saved_count=kwargs.get('saved_count', 0),
            failed_count=kwargs.get('failed_count', 0),
            skipped_count=kwargs.get('skipped_count', 0),
            error_code=kwargs.get('error_code'),
            error_summary=kwargs.get('error_summary'),
            api_success_count=kwargs.get('api_success_count', 0),
            api_fail_count=kwargs.get('api_fail_count', 0),
            no_price_count=kwargs.get('no_price_count', 0)
        )
        await self.session.execute(stmt)