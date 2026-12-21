# src/tracker/outcome_calculator.py
import asyncio
import logging
import math
from datetime import datetime, timedelta, timezone

from sqlalchemy import select, or_, and_
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.database.models import Signal, PriceTick, Outcome

logger = logging.getLogger(__name__)

CALCULATION_VERSION = "v0.6"
SLOT_POLICY_VERSION = "uniform_10m_v1"
QUALITY_POLICY_VERSION = "realizable_peak_v1"

SAMPLING_INTERVAL_MINUTES = 10
HORIZON_MINUTES = 2880
SLOT_SECONDS = SAMPLING_INTERVAL_MINUTES * 60
EXPECTED_SLOTS = HORIZON_MINUTES // SAMPLING_INTERVAL_MINUTES  # 288

SPIKE_UP_RATIO = 50.0
REVERT_DOWN_RATIO = 0.02
MIN_PLAUSIBLE_PRICE = 1e-20
MAX_PLAUSIBLE_PRICE = 1e6

ELIGIBLE_STATUSES = ('APPROVED', 'REJECTED', 'UNVERIFIED')
EXTREME_MFE_PCT = 10000.0
BATCH_SIZE = 50


def _aware(dt):
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


class OutcomeCalculator:
    """
    Slots: uniform 10-minute slots measured FROM decision_at.
      slot k covers ((k-1)*600s, k*600s], k = 1..288
      T0 snapshot (delta <= 0) is not a post-entry observation.
      Only COMPLETED slots count as expected -> coverage_ratio <= 1.

    Quality (realizable_peak_v1):
      A peak lasting one sampling interval and reverting >=98% is NOT
      realizable at our resolution. Excluded from MFE, kept in MAE and
      in coverage. Implausible price scale excluded from both.
      Raw values are never deleted.
    """

    def __init__(self, session: AsyncSession):
        self.session = session

    @staticmethod
    def _slot_index(decision_at, observed_at):
        delta = (observed_at - decision_at).total_seconds()
        if delta <= 0:
            return None
        idx = math.ceil(delta / SLOT_SECONDS)
        if idx < 1 or idx > EXPECTED_SLOTS:
            return None
        return idx

    @staticmethod
    def _series_flags(ticks):
        by_time = {}
        for t in ticks:
            if t.price_usd is not None:
                by_time.setdefault(t.observed_at, t.price_usd)
        items = sorted(by_time.items())
        peaks, scale_bad = set(), set()
        for i, (ts, px) in enumerate(items):
            if (not math.isfinite(px) or px < MIN_PLAUSIBLE_PRICE
                    or px > MAX_PLAUSIBLE_PRICE):
                scale_bad.add(ts)
                continue
            if 0 < i < len(items) - 1:
                prev_px, next_px = items[i - 1][1], items[i + 1][1]
                if (prev_px > 0 and next_px > 0
                        and math.isfinite(prev_px) and math.isfinite(next_px)
                        and px / prev_px >= SPIKE_UP_RATIO
                        and next_px / px <= REVERT_DOWN_RATIO):
                    peaks.add(ts)
        return peaks, scale_bad

    async def _select_signals(self, recalculate_all: bool, now):
        stmt = select(Signal).where(
            Signal.status.in_(ELIGIBLE_STATUSES),
            Signal.token_id.isnot(None),
            Signal.decision_at.isnot(None),
        )
        if not recalculate_all:
            horizon_cutoff = now - timedelta(minutes=HORIZON_MINUTES)
            settled = (
                select(Outcome.outcome_id)
                .where(
                    Outcome.decision_id == Signal.decision_id,
                    Outcome.horizon_minutes == HORIZON_MINUTES,
                    Outcome.calculation_version == CALCULATION_VERSION,
                    or_(
                        Outcome.outcome_status == 'FINAL',
                        Outcome.outcome_status.in_(
                            ('INVALID_ENTRY_PRICE', 'INVALID_TIME_WINDOW')),
                        and_(
                            Outcome.outcome_status == 'NO_VALID_PRICE_TICKS',
                            Signal.decision_at <= horizon_cutoff,
                        ),
                    ),
                ).exists()
            )
            stmt = stmt.where(~settled)
        if not recalculate_all:
            stmt = stmt.where(
                Signal.decision_at <= now - timedelta(minutes=HORIZON_MINUTES + 30))  # maturity grace
        stmt = stmt.order_by(Signal.decision_at)
        return (await self.session.execute(stmt)).scalars().all()

    async def _upsert(self, rows):
        for attempt in range(3):
            try:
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
                        'artifact_ticks_excluded': stmt.excluded.artifact_ticks_excluded,
                        'price_scale_suspect': stmt.excluded.price_scale_suspect,
                    },
                )
                await self.session.execute(stmt)
                await self.session.commit()
                return len(rows)
            except Exception as e:
                logger.warning(f"⚠️ upsert retry {attempt + 1}/3: {type(e).__name__}")
                try:
                    await self.session.rollback()
                except Exception:
                    pass
                if attempt == 2:
                    raise
                await asyncio.sleep(3 * (attempt + 1))
        return 0

    async def calculate_outcomes(self, recalculate_all: bool = False):
        now = datetime.now(timezone.utc)
        signals = await self._select_signals(recalculate_all, now)
        if not signals:
            logger.info(f"✅ Outcomes {CALCULATION_VERSION}: nothing to do")
            return

        mode = "RECALCULATE_ALL" if recalculate_all else "INCREMENTAL"
        logger.info(f"▶️ Outcomes {CALCULATION_VERSION} [{mode}]: {len(signals)} decisions")

        totals = dict(final=0, provisional=0, no_ticks=0, invalid_entry=0,
                      invalid_window=0, extreme=0, multi_pair=0,
                      peak_excluded=0, scale_excluded=0, scale_decisions=0)
        written = 0

        for start in range(0, len(signals), BATCH_SIZE):
            batch = signals[start:start + BATCH_SIZE]
            ids = list({s.token_id for s in batch})
            earliest = min(_aware(s.decision_at) for s in batch)
            latest_end = min(now, max(_aware(s.decision_at) for s in batch)
                             + timedelta(minutes=HORIZON_MINUTES))

            ticks = (await self.session.execute(
                select(PriceTick.token_id, PriceTick.observed_at,
                       PriceTick.price_usd, PriceTick.source, PriceTick.pair_id)
                .where(
                    PriceTick.token_id.in_(ids),
                    PriceTick.observation_status == 'OK',
                    PriceTick.price_usd.isnot(None),
                    PriceTick.observed_at >= earliest,
                    PriceTick.observed_at <= latest_end,
                ).order_by(PriceTick.observed_at)
            )).all()

            by_token = {}
            for t in ticks:
                by_token.setdefault(t.token_id, []).append(t)
            flags = {tid: self._series_flags(ts) for tid, ts in by_token.items()}

            rows = []
            for sig in batch:
                decision_at = _aware(sig.decision_at)
                if decision_at is None or decision_at > now:
                    rows.append(self._row(sig, now, 'INVALID_TIME_WINDOW',
                                          None, None, 0, 0, None, None, 0, False))
                    totals['invalid_window'] += 1
                    continue

                entry = sig.price_usd_t0
                if (entry is None or not math.isfinite(entry) or entry <= 0
                        or entry < MIN_PLAUSIBLE_PRICE
                        or entry > MAX_PLAUSIBLE_PRICE):
                    rows.append(self._row(sig, now, 'INVALID_ENTRY_PRICE',
                                          entry, None, 0, 0, None, None, 0, True))
                    totals['invalid_entry'] += 1
                    continue

                horizon_end = decision_at + timedelta(minutes=HORIZON_MINUTES)
                horizon_reached = now >= horizon_end
                eval_end = min(now, horizon_end)
                expected = min(EXPECTED_SLOTS,
                               int((eval_end - decision_at).total_seconds() // SLOT_SECONDS))

                peaks, scale_bad = flags.get(sig.token_id, (set(), set()))
                mfe, mae = 0.0, 0.0
                slots, sources, pairs = set(), set(), set()
                priced_seen = False
                n_peak_excl = n_scale_excl = 0

                for t in by_token.get(sig.token_id, []):
                    obs = _aware(t.observed_at)
                    if obs is None or obs <= decision_at or obs > horizon_end:
                        continue
                    if t.observed_at in scale_bad:
                        n_scale_excl += 1
                        continue
                    px = t.price_usd
                    if px is None or not math.isfinite(px) or px <= 0:
                        continue
                    priced_seen = True
                    ch = ((px - entry) / entry) * 100.0
                    if not math.isfinite(ch):
                        continue

                    if t.observed_at in peaks:
                        n_peak_excl += 1
                    elif ch > mfe:
                        mfe = ch
                    if ch < mae:
                        mae = ch

                    idx = self._slot_index(decision_at, obs)
                    if idx is not None and idx <= expected:
                        slots.add(idx)
                        sources.add(t.source)
                        if t.pair_id is not None:
                            pairs.add(t.pair_id)

                totals['peak_excluded'] += n_peak_excl
                totals['scale_excluded'] += n_scale_excl
                scale_flag = n_scale_excl > 0
                if scale_flag:
                    totals['scale_decisions'] += 1

                if not priced_seen:
                    rows.append(self._row(sig, now, 'NO_VALID_PRICE_TICKS',
                                          entry, None, expected, 0, None, None,
                                          n_peak_excl + n_scale_excl, scale_flag))
                    totals['no_ticks'] += 1
                    continue

                observed = len(slots)
                coverage = (observed / expected) if expected > 0 else None
                status = 'FINAL' if horizon_reached else 'PROVISIONAL'
                totals['final' if horizon_reached else 'provisional'] += 1

                if sources == {'dexscreener_batch_v1'}:
                    prov = 'MEASURED'
                elif 'dexscreener_batch_v1' in sources:
                    prov = 'PARTIAL_RETRO'
                else:
                    prov = 'RETRO_ESTIMATE'

                if mfe > EXTREME_MFE_PCT:
                    totals['extreme'] += 1
                    logger.warning(f"⚠️ EXTREME_FINITE_RETURN {sig.symbol} "
                                   f"decision={sig.decision_id} mfe={mfe:.1f}% (raw kept)")
                if len(pairs) > 1:
                    totals['multi_pair'] += 1
                    logger.warning(f"⚠️ PAIR_IDENTITY_MISMATCH {sig.symbol} "
                                   f"decision={sig.decision_id} pairs={len(pairs)}")
                if n_peak_excl:
                    logger.info(f"🛡️ UNREALIZABLE_PEAK excluded {n_peak_excl} "
                                f"{sig.symbol} decision={sig.decision_id}")

                rows.append(self._row(sig, now, status, entry, (mfe, mae),
                                      expected, observed, coverage, prov,
                                      n_peak_excl + n_scale_excl, scale_flag))

            if rows:
                written += await self._upsert(rows)

            if (start // BATCH_SIZE) % 10 == 0:
                logger.info(f"… progress {min(start + BATCH_SIZE, len(signals))}/{len(signals)}")

        logger.info(
            f"✅ Outcomes {CALCULATION_VERSION} [{mode}] "
            f"slots={SLOT_POLICY_VERSION} quality={QUALITY_POLICY_VERSION} "
            f"written={written} final={totals['final']} prov={totals['provisional']} "
            f"no_ticks={totals['no_ticks']} invalid_entry={totals['invalid_entry']} "
            f"invalid_window={totals['invalid_window']} extreme={totals['extreme']} "
            f"multi_pair={totals['multi_pair']} "
            f"peak_excluded={totals['peak_excluded']} scale_excluded={totals['scale_excluded']} "
            f"scale_decisions={totals['scale_decisions']}"
        )

    @staticmethod
    def _row(sig, now, status, entry, mfe_mae, expected, observed,
             coverage, prov, excluded, scale_flag):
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
            coverage_quality=prov,
            calculation_version=CALCULATION_VERSION,
            calculated_at=now,
            artifact_ticks_excluded=excluded,
            price_scale_suspect=scale_flag,
        )