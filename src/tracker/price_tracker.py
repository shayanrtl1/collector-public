# src/tracker/price_tracker.py
import logging
from datetime import datetime, timedelta, timezone

import httpx
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.database.models import Signal, PriceTick, Pair

logger = logging.getLogger(__name__)

CHAIN_MAP = {
    'ethereum': 'ethereum', 'bsc': 'bsc', 'polygon': 'polygon',
    'arbitrum': 'arbitrum', 'base': 'base', 'solana': 'solana',
}
EVM_CHAINS = {'ethereum', 'bsc', 'polygon', 'arbitrum', 'base'}
PAIR_POLICY_VERSION = 'reference_pair_v1'


def _norm(chain: str, addr: str) -> str:
    if not addr:
        return ''
    a = str(addr).strip()
    return a.lower() if chain in EVM_CHAINS else a


class PriceTracker:
    """
    Pair policy: reference_pair_v1
      Each decision is evaluated ONLY on the pair chosen at T0
      (signals.pair_address). A different pool is NEVER substituted.
      Every priced tick MUST carry a registered pair_id.
    """

    def __init__(self, session: AsyncSession):
        self.session = session
        self.client = httpx.AsyncClient(timeout=15.0)

    async def get_due_tokens(self):
        now = datetime.now(timezone.utc)
        cutoff = now - timedelta(hours=48)
        stmt = select(Signal).where(
            Signal.observed_at >= cutoff,
            Signal.status.in_(['APPROVED', 'REJECTED', 'UNVERIFIED']),
        )
        signals = (await self.session.execute(stmt)).scalars().all()

        due = []
        for sig in signals:
            if sig.token_id is None or not sig.pair_address:
                continue
            obs = sig.observed_at
            if obs.tzinfo is None:
                obs = obs.replace(tzinfo=timezone.utc)
            if (now - obs).total_seconds() / 60 > 2880:
                continue

            last = (await self.session.execute(
                select(PriceTick.observed_at)
                .where(PriceTick.token_id == sig.token_id)
                .order_by(PriceTick.observed_at.desc()).limit(1)
            )).scalar_one_or_none()
            if last is not None:
                if last.tzinfo is None:
                    last = last.replace(tzinfo=timezone.utc)
                if (now - last).total_seconds() / 60 < 4:
                    continue

            due.append({
                'token_id': sig.token_id,
                'token_address': sig.token_address,
                'chain_id': sig.chain_id,
                'decision_id': sig.decision_id,
                'ref_pair_address': sig.pair_address,
            })
        seen = set()
        deduped = []
        for d in due:
            key = (d['token_id'], _norm(d['chain_id'], d['ref_pair_address']))
            if key in seen:
                continue
            seen.add(key)
            deduped.append(d)
        logger.info(f"due dedupe: {len(due)} -> {len(deduped)}")
        return deduped

    @staticmethod
    def _entry(chain: str, pair: dict):
        base = (pair.get('baseToken') or {}).get('address', '')
        paddr = pair.get('pairAddress', '')
        if not base or not paddr:
            return None
        return _norm(chain, base), _norm(chain, paddr), {
            'pair_address': paddr,
            'dex_id': pair.get('dexId'),
            'price': float(pair.get('priceUsd') or 0),
            'liq': float((pair.get('liquidity') or {}).get('usd') or 0),
            'vol_5m': float((pair.get('volume') or {}).get('m5') or 0),
            'vol_1h': float((pair.get('volume') or {}).get('h1') or 0),
            'buys_5m': int((pair.get('txns') or {}).get('m5', {}).get('buys') or 0),
            'sells_5m': int((pair.get('txns') or {}).get('m5', {}).get('sells') or 0),
        }

    def _collect(self, chain: str, pairs: list, out: dict):
        for p in pairs:
            e = self._entry(chain, p)
            if e:
                b, pa, info = e
                out.setdefault(b, {})[pa] = info

    async def _fetch_batch(self, chain: str, addrs: list):
        out = {}
        url = (f"https://api.dexscreener.com/tokens/v1/"
               f"{CHAIN_MAP.get(chain, chain)}/{','.join(addrs)}")
        resp = await self.client.get(url)
        resp.raise_for_status()
        data = resp.json()
        self._collect(chain, data if isinstance(data, list)
                      else (data.get('pairs') or []), out)
        return out

    async def _fetch_single(self, chain: str, address: str):
        out = {}
        try:
            resp = await self.client.get(
                f"https://api.dexscreener.com/latest/dex/tokens/{address}")
            resp.raise_for_status()
            self._collect(chain, resp.json().get('pairs') or [], out)
        except Exception as e:
            logger.warning(f"fallback failed {address[:12]}: {e}")
        return out

    async def _ensure_pair_id(self, token_id, chain, pair_address, dex_id):
        norm = _norm(chain, pair_address)
        rows = (await self.session.execute(
            select(Pair.pair_id, Pair.pair_address).where(Pair.token_id == token_id)
        )).all()
        for pid, paddr in rows:
            if _norm(chain, paddr) == norm:
                return pid
        await self.session.execute(
            pg_insert(Pair).values(
                token_id=token_id, pair_address=pair_address, dex_id=dex_id,
                first_seen_at=datetime.now(timezone.utc), is_active=True,
            ).on_conflict_do_nothing(constraint='pairs_token_id_pair_address_key')
        )
        return (await self.session.execute(
            select(Pair.pair_id).where(Pair.token_id == token_id,
                                       Pair.pair_address == pair_address)
        )).scalar_one_or_none()

    async def fetch_and_save_prices(self, due_tokens):
        if not due_tokens:
            logger.info("No tokens due for price tracking.")
            return 0, 0, 0

        chains = {}
        for t in due_tokens:
            chains.setdefault(t['chain_id'].lower(), []).append(t)

        ok = fail = noprice = switched = 0
        now = datetime.now(timezone.utc)

        for chain, tokens in chains.items():
            uniq = list({(_norm(chain, t['token_address'])): t['token_address']
                         for t in tokens}.items())
            for i in range(0, len(uniq), 30):
                chunk = uniq[i:i + 30]
                batch_tokens = [t for t in tokens
                                if _norm(chain, t['token_address'])
                                in {k for k, _ in chunk}]
                scheduled_at = datetime.now(timezone.utc)
                pmap = {}
                try:
                    pmap = await self._fetch_batch(chain, [k for k, _ in chunk])
                except Exception as e:
                    logger.error(f"v1 batch error ({chain}): {e}")
                    fail += len(batch_tokens)

                for k, raw in chunk:
                    if k not in pmap:
                        got = await self._fetch_single(chain, raw)
                        if k in got:
                            pmap[k] = got[k]

                saved = 0
                for t in batch_tokens:
                    key = _norm(chain, t['token_address'])
                    ref = _norm(chain, t['ref_pair_address'])
                    avail = pmap.get(key, {})
                    info = avail.get(ref)

                    if avail:
                        best = max(avail.items(), key=lambda kv: kv[1]['liq'])
                        if best[0] != ref:
                            switched += 1

                    if info and info['price'] > 0:
                        pid = await self._ensure_pair_id(
                            t['token_id'], chain, info['pair_address'], info['dex_id'])
                        tick = PriceTick(
                            token_id=t['token_id'], pair_id=pid,
                            decision_id=t['decision_id'],
                            scheduled_at=scheduled_at, observed_at=now, stored_at=now,
                            price_usd=info['price'], liquidity_usd=info['liq'],
                            volume_5m=info['vol_5m'], volume_1h=info['vol_1h'],
                            buys_5m=info['buys_5m'], sells_5m=info['sells_5m'],
                            source='dexscreener_batch_v1', observation_status='OK',
                        )
                        saved += 1
                    else:
                        status = ('REFERENCE_PAIR_NOT_FOUND' if avail else 'NO_PRICE')
                        tick = PriceTick(
                            token_id=t['token_id'], pair_id=None,
                            decision_id=t['decision_id'],
                            scheduled_at=scheduled_at, observed_at=now, stored_at=now,
                            source='dexscreener_batch_v1', observation_status=status,
                        )
                        noprice += 1
                    self.session.add(tick)

                try:
                    await self.session.commit()
                    ok += saved
                    logger.info(f"✅ Saved {saved} ticks {chain} batch {i//30+1} "
                                f"policy={PAIR_POLICY_VERSION}")
                except Exception as e:
                    logger.error(f"commit error ({chain}): {e}")
                    await self.session.rollback()
                    fail += len(batch_tokens)

        if switched:
            logger.info(f"ℹ️ reference_pair differs from max-liq pair in {switched} cases "
                        f"(NOT substituted)")
        return ok, fail, noprice