# src/re_evaluation/worker.py
import asyncio
import logging
import uuid
from datetime import datetime, timezone
from sqlalchemy import select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.database.models import Signal, ReEvaluationQueue
from src.database.repository import SignalRepository
from src.database.idempotency import make_reevaluation_idempotency_key
from src.scanner.dexscreener import DexScreenerScanner
from src.security.provider import SecurityDataProvider
from src.scanner.filters import SecurityFilters
from main import flatten_pair

logger = logging.getLogger(__name__)

LEASE_DURATION_SECONDS = 300  # 5 دقیقه


class ReEvaluationWorker:
    def __init__(self, session: AsyncSession):
        self.session = session
        self.scanner = DexScreenerScanner()
        self.security_provider = SecurityDataProvider()
        self.signal_repo = SignalRepository(session)

    async def _recover_stuck_tasks(self):
        """وظایف گیرکرده در PROCESSING با lease منقضی را بازیابی می‌کند"""
        stmt = text("""
            UPDATE re_evaluation_queue
            SET status = CASE
                    WHEN attempt_number >= max_attempts THEN 'CANCELLED'
                    ELSE 'PENDING'
                 END,
                claimed_at = NULL,
                lease_expires_at = NULL,
                last_error = COALESCE(last_error || ' | ', '') || 'LEASE_EXPIRED'
            WHERE status = 'PROCESSING'
              AND lease_expires_at < NOW()
        """)
        result = await self.session.execute(stmt)
        if result.rowcount:
            logger.warning(f"🔄 Recovered {result.rowcount} stuck tasks")
        await self.session.commit()

    async def claim_next_task(self):
        """یک وظیفه due را با FOR UPDATE SKIP LOCKED قفل می‌کند"""
        await self._recover_stuck_tasks()

        # ✅ اصلاح: make_interval به جای INTERVAL literal
        stmt = text("""
            UPDATE re_evaluation_queue
            SET status = 'PROCESSING',
                claimed_at = NOW(),
                lease_expires_at = NOW() + make_interval(secs => :lease_seconds),
                attempt_number = attempt_number + 1
            WHERE queue_id = (
                SELECT queue_id
                FROM re_evaluation_queue
                WHERE status = 'PENDING'
                  AND next_check_at <= NOW()
                  AND attempt_number < max_attempts
                ORDER BY next_check_at
                FOR UPDATE SKIP LOCKED
                LIMIT 1
            )
            RETURNING queue_id, parent_decision_id, evaluation_stage, attempt_number
        """)

        result = await self.session.execute(stmt, {"lease_seconds": LEASE_DURATION_SECONDS})
        row = result.fetchone()
        await self.session.commit()

        if not row:
            return None

        return {
            'queue_id': row[0],
            'parent_decision_id': row[1],
            'evaluation_stage': row[2],
            'attempt_number': row[3],
        }

    async def process_task(self, task: dict) -> bool:
        queue_id = task['queue_id']
        parent_decision_id = task['parent_decision_id']
        stage = task['evaluation_stage']

        try:
            parent_stmt = select(Signal).where(Signal.decision_id == parent_decision_id)
            parent_signal = (await self.session.execute(parent_stmt)).scalar_one_or_none()

            if not parent_signal:
                await self._mark_cancelled(queue_id, "PARENT_SIGNAL_NOT_FOUND")
                return False

            logger.info(f"🔄 Re-evaluating {parent_signal.symbol} ({parent_signal.chain_id}) at {stage}")

            pairs = await self.scanner.get_token_pairs(parent_signal.token_address)
            best_pair = self.scanner.select_best_pair(pairs) if pairs else None
            if not best_pair:
                await self._mark_cancelled(queue_id, "NO_PAIR_FOUND")
                return False

            flat = flatten_pair(best_pair)
            security_snapshot = await self.security_provider.assess_security(
                parent_signal.chain_id, parent_signal.token_address,
                flat.get('pairAddress')
            )
            status, reject_reasons, metadata = SecurityFilters.apply_filters(flat, security_snapshot)

            idem_key = make_reevaluation_idempotency_key(stage, parent_decision_id)

            holder_field = security_snapshot.get('holder_count')
            honeypot_field = security_snapshot.get('is_honeypot')
            buy_tax_field = security_snapshot.get('buy_tax')
            sell_tax_field = security_snapshot.get('sell_tax')
            top10_field = security_snapshot.get('top10_holders_pct')
            feats = metadata.get('features') or {}

            new_decision_id = uuid.uuid4()
            now = datetime.now(timezone.utc)

            signal_data = {
                'chain_id': parent_signal.chain_id,
                'token_address': parent_signal.token_address,
                'pair_address': flat['pairAddress'],
                'dex_id': flat.get('dexId'),
                'symbol': flat['symbol'],
                'source_timestamp': now,
                'observed_at': now,
                'decision_id': new_decision_id,
                'decision_at': now,
                'pair_age_minutes': metadata.get('pair_age_minutes'),
                'price_usd_t0': feats.get('price_usd'),
                'liquidity_usd_t0': feats.get('tvl'),
                'fdv_usd_t0': flat.get('fdv'),
                'volume_5m_t0': flat.get('volume5m'),
                'volume_1h_t0': flat.get('volume1h'),
                'txns_5m_buys_t0': flat.get('buys5m'),
                'txns_5m_sells_t0': flat.get('sells5m'),
                'txns_1h_buys_t0': flat.get('buys1h'),
                'txns_1h_sells_t0': flat.get('sells1h'),
                'price_change_5m_t0': flat.get('priceChange5m'),
                'price_change_1h_t0': flat.get('priceChange1h'),
                'is_honeypot': honeypot_field.value if honeypot_field.is_usable_for_hard_filter else None,
                'buy_tax': buy_tax_field.value if buy_tax_field.is_usable_for_hard_filter else None,
                'sell_tax': sell_tax_field.value if sell_tax_field.is_usable_for_hard_filter else None,
                'holder_count': holder_field.value.get('holder_count') if isinstance(holder_field.value, dict) and holder_field.is_usable_for_hard_filter else None,
                'top10_holders_pct': top10_field.value if top10_field.is_usable_for_hard_filter else None,
                'holder_data_status': holder_field.status.value,
                'holder_data_source': holder_field.source,
                'data_quality_status': metadata.get('data_quality_status'),
                'evaluation_stage': stage,
                'features_vector': feats,
                'reject_reasons': reject_reasons,
                'status': status,
            }

            new_signal = await self.signal_repo.save_signal(
                signal_data,
                idempotency_key=idem_key,
                parent_decision_id=parent_decision_id,
            )

            if new_signal is None:
                await self._mark_done(queue_id, None, "ALREADY_PROCESSED")
                return True

            await self._mark_done(queue_id, new_signal.decision_id, None)
            logger.info(f"✅ Re-eval {stage} {parent_signal.symbol}: {status} {reject_reasons or ''}")
            return True

        except Exception as e:
            logger.error(f"❌ Re-evaluation failed: {e}")
            await self.session.rollback()
            await self._mark_retry_or_cancel(queue_id, str(e)[:500], task['attempt_number'])
            return False

    async def _mark_done(self, queue_id, result_decision_id, note=None):
        stmt = (
            update(ReEvaluationQueue)
            .where(ReEvaluationQueue.queue_id == queue_id)
            .values(status='DONE', result_decision_id=result_decision_id,
                    claimed_at=None, lease_expires_at=None, last_error=note)
        )
        await self.session.execute(stmt)
        await self.session.commit()

    async def _mark_cancelled(self, queue_id, error_msg):
        stmt = (
            update(ReEvaluationQueue)
            .where(ReEvaluationQueue.queue_id == queue_id)
            .values(status='CANCELLED', last_error=error_msg,
                    claimed_at=None, lease_expires_at=None)
        )
        await self.session.execute(stmt)
        await self.session.commit()

    async def _mark_retry_or_cancel(self, queue_id, error_msg, attempt_number):
        new_status = 'CANCELLED' if attempt_number >= 3 else 'PENDING'
        stmt = (
            update(ReEvaluationQueue)
            .where(ReEvaluationQueue.queue_id == queue_id)
            .values(status=new_status, last_error=error_msg,
                    claimed_at=None, lease_expires_at=None)
        )
        await self.session.execute(stmt)
        await self.session.commit()

    async def run_once(self, max_tasks: int = 5) -> dict:
        processed = success = failed = 0

        for _ in range(max_tasks):
            task = None
            # ✅ retry برای قطعی‌های لحظه‌ای pooler
            for attempt in range(3):
                try:
                    task = await self.claim_next_task()
                    break
                except Exception as e:
                    logger.warning(f"⚠️ claim attempt {attempt + 1} failed: {e}")
                    await self.session.rollback()
                    await asyncio.sleep(2)
            if task is None:
                break

            processed += 1
            ok = await self.process_task(task)
            if ok:
                success += 1
            else:
                failed += 1

        return {'processed': processed, 'success': success, 'failed': failed}