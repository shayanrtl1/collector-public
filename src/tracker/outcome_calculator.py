# src/tracker/outcome_calculator.py
import logging
import math
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.database.models import Signal, PriceTick, Outcome

logger = logging.getLogger(__name__)

CALCULATION_VERSION = "v0.6"
SLOT_POLICY_VERSION = "uniform_10m_v1"

SAMPLING_INTERVAL_MINUTES = 10
HORIZON_MINUTES = 2880
SLOT_SECONDS = SAMPLING_INTERVAL_MINUTES * 60
EXPECTED_SLOTS = HORIZON_MINUTES // SAMPLING_INTERVAL_MINUTES  # 288

ELIGIBLE_STATUSES = ('APPROVED', 'REJECTED', 'UNVERIFIED')
EXTREME_MFE_PCT = 10000.0
BATCH_SIZE = 400


def _aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


class OutcomeCalculator:
    """
    Slot policy: uniform 10-minute slots measured FROM decision_at.
      slot k covers ((k-1)*600s, k*600s] after decision_at, k = 1..288
      - the T0 snapshot (delta <= 0) is NOT a post-entry observation
      - only COMPLETED slots are counted as expected
      - multiple ticks in one slot count once
    Guarantees: 0 <= observed_ticks <= expected_ticks, coverage_ratio <= 1
    """

    def __init__(self, session: AsyncSession):
        self.session = session

    @staticmethod
    def _slot_index(decision_at: datetime, observed_at: datetime) -> int | None:
        delta = (observed_at - decision_at).total_seconds()
        if delta <= 0:
            return None
        idx = math.ceil(delta / SLOT_SECONDS)
        if idx < 1 or idx > EXPECTED_SLOTS:
            return None
        return idx

    async def _select_signals(self, recalculate_all: bool):
        stmt = select(Signal).where(
            Signal.status.in_(ELIGIBLE_STATUSES),
            Signal.token_id.isnot(None),
            Signal.decision_at.isnot(None),
        )
        if not recalculate_all:
            already_final = (
                select(Outcome.outcome_id)
                .where(
                    Outcome.decision_id == Signal.decision_id,
                    Outcome.horizon_minutes == HORIZON_MINUTES,
                    Outcome.outcome_status == 'FINAL',
                    Outcome.calculation_version == CALCULATION_VERSION,
                )
                .exists()
            )
            stmt = stmt.where(~already_final)
        return (await self.session.execute(stmt)).scalars().all()

    async def calculate_outcomes(self, recalculate_all: bool = False):
        now = datetime.now(timezone.utc)
        signals = await self._select_signals(recalculate_all)

        if not signals:
            logger.info(f"✅ Outcomes {CALCULATION_VERSION}: nothing to do")
            return

        mode = "RECALCULATE_ALL" if recalculate_all else "INCREMENTAL"
        logger.info(f"▶️ Outcomes {CALCULATION_VERSION} [{mode}]: {len(signals)} decisions")

        totals = dict(final=0, provisional=0, no_ticks=0,
                      invalid_entry=0, invalid_window=0, extreme=0, multi_pair=0)
        rows_written = 0

        for start in range(0, len(signals), BATCH_SIZE):
            batch = signals[start:start + BATCH_SIZE]
            ids = list({s.token_id for s in batch})
            earliest = min(_aware(s.decision_at) for s in batch)

            tick_stmt = (
                select(PriceTick.token_id, PriceTick.observed_at,
                       PriceTick.price_usd, PriceTick.source, PriceTick.pair_id)
                .where(
                    PriceTick.token_id.in_(ids),
                    PriceTick.observation_status == 'OK',
                    PriceTick.price_usd.isnot(None),
                    PriceTick.observed_at >= earliest,
                    PriceTick.observed_at <= now,
                )
                .order_by(PriceTick.observed_at)
            )
            ticks = (await self.session.execute(tick_stmt)).all()

            by_token: dict = {}
            for t in ticks:
                by_token.setdefault(t.token_id, []).append(t)

            rows = []
            for sig in batch:
                decision_at = _aware(sig.decision_at)
                if decision_at is None or decision_at > now:
                    rows.append(self._row(sig, now, 'INVALID_TIME_WINDOW',
                                          None, None, 0, 0, None, None))
                    totals['invalid_window'] += 1
                    continue

                entry = sig.price_usd_t0
                if entry is None or not math.isfinite(entry) or entry <= 0:
                    rows.append(self._row(sig, now, 'INVALID_ENTRY_PRICE',
                                          entry, None, 0, 0, None, None))
                    totals['invalid_entry'] += 1
                    continue

                horizon_end = decision_at + timedelta(minutes=HORIZON_MINUTES)
                horizon_reached = now >= horizon_end
                eval_end = min(now, horizon_end)

                elapsed = (eval_end - decision_at).total_seconds()
                expected = min(EXPECTED_SLOTS, int(elapsed // SLOT_SECONDS))

                mfe = 0.0
                mae = 0.0
                slots: set[int] = set()
                sources: set[str] = set()
                pairs: set = set()
                priced_seen = False

                for t in by_token.get(sig.token_id, []):
                    obs = _aware(t.observed_at)
                    if obs is None or obs <= decision_at or obs > horizon_end:
                        continue
                    px = t.price_usd
                    if px is None or not math.isfinite(px) or px <= 0:
                        continue
                    priced_seen = True

                    ch = ((px - entry) / entry) * 100.0
                    if not math.isfinite(ch):
                        continue
                    if ch > mfe:
                        mfe = ch
                    if ch < mae:
                        mae = ch

                    idx = self._slot_index(decision_at, obs)
                    if idx is not None and idx <= expected:
                        slots.add(idx)
                        sources.add(t.source)
                        if t.pair_id is not None:
                            pairs.add(t.pair_id)

                if not priced_seen:
                    rows.append(self._row(sig, now, 'NO_VALID_PRICE_TICKS',
                                          entry, None, expected, 0, None, None))
                    totals['no_ticks'] += 1
                    continue

                observed = len(slots)
                coverage = (observed / expected) if expected > 0 else None
                status = 'FINAL' if horizon_reached else 'PROVISIONAL'
                totals['final' if horizon_reached else 'provisional'] += 1

                if sources == {'dexscreener_batch_v1'}:
                    provenance = 'MEASURED'
                elif 'dexscreener_batch_v1' in sources:
                    provenance = 'PARTIAL_RETRO'
                else:
                    provenance = 'RETRO_ESTIMATE'

                if mfe > EXTREME_MFE_PCT:
                    totals['extreme'] += 1
                    logger.warning(
                        f"⚠️ EXTREME_FINITE_RETURN {sig.symbol} "
                        f"decision={sig.decision_id} mfe={mfe:.1f}% (raw kept)"
                    )
                if len(pairs) > 1:
                    totals['multi_pair'] += 1
                    logger.warning(
                        f"⚠️ PAIR_IDENTITY_MISMATCH {sig.symbol} "
                        f"decision={sig.decision_id} pairs={len(pairs)}"
                    )

                rows.append(self._row(sig, now, status, entry,
                                      (mfe, mae), expected, observed,
                                      coverage, provenance))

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
                rows_written += len(rows)

            await self.session.commit()

        logger.info(
            f"✅ Outcomes {CALCULATION_VERSION} [{mode}] "
            f"policy={SLOT_POLICY_VERSION} written={rows_written} "
            f"final={totals['final']} provisional={totals['provisional']} "
            f"no_ticks={totals['no_ticks']} invalid_entry={totals['invalid_entry']} "
            f"invalid_window={totals['invalid_window']} "
            f"extreme_flagged={totals['extreme']} multi_pair_flagged={totals['multi_pair']}"
        )

    @staticmethod
    def _row(sig, now, status, entry, mfe_mae, expected, observed, coverage, provenance):
        mfe, mae = (mfe_mae if mfe_mae else (None, None))
        return dict(
            decision_id=sig.decision_id,
            horizon_minutes=HORIZON_MINUTES,
            outcome_status=status,
            entry_reference_price=entry,
            sampled_mfe_pct=mfe,
            sampled_mae_pct=mae,
            expected_ticks=expected,
            observed_ticks=observed,
            coverage_ratio=coverage,
            coverage_quality=provenance,
            calculation_version=CALCULATION_VERSION,
            calculated_at=now,
        )