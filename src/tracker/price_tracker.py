# src/tracker/price_tracker.py
import logging
from datetime import datetime, timedelta, timezone
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
import httpx

from src.database.models import Signal, PriceTick, Pair

logger = logging.getLogger(__name__)

CHAIN_MAP = {
    'ethereum': 'ethereum', 'bsc': 'bsc', 'polygon': 'polygon',
    'arbitrum': 'arbitrum', 'base': 'base', 'solana': 'solana',
}


class PriceTracker:
    def __init__(self, session: AsyncSession):
        self.session = session
        self.client = httpx.AsyncClient(timeout=15.0)

    async def get_due_tokens(self):
        cutoff = datetime.now(timezone.utc) - timedelta(hours=48)
        stmt = select(Signal).where(
            Signal.observed_at >= cutoff,
            Signal.status.in_(['APPROVED', 'REJECTED', 'UNVERIFIED'])
        )
        result = await self.session.execute(stmt)
        signals = result.scalars().all()

        due_tokens = []
        now = datetime.now(timezone.utc)

        for sig in signals:
            if sig.token_id is None:
                continue
            obs_at = sig.observed_at
            if obs_at.tzinfo is None:
                obs_at = obs_at.replace(tzinfo=timezone.utc)
            if (now - obs_at).total_seconds() / 60 > 2880:
                continue

            last_stmt = select(PriceTick).where(
                PriceTick.token_id == sig.token_id
            ).order_by(PriceTick.observed_at.desc()).limit(1)
            last_tick = (await self.session.execute(last_stmt)).scalar_one_or_none()
            if last_tick:
                last_obs = last_tick.observed_at
                if last_obs.tzinfo is None:
                    last_obs = last_obs.replace(tzinfo=timezone.utc)
                if (now - last_obs).total_seconds() / 60 < 4:
                    continue

            due_tokens.append({
                'token_id': sig.token_id,
                'token_address': sig.token_address,
                'chain_id': sig.chain_id,
                'decision_id': sig.decision_id,
            })
        return due_tokens

    @staticmethod
    def _pair_entry(chain: str, pair: dict):
        base_addr = (pair.get('baseToken') or {}).get('address', '')
        if not base_addr:
            return None
        if chain != 'solana':
            base_addr = base_addr.lower()
        liq = float((pair.get('liquidity') or {}).get('usd') or 0)
        return base_addr, {
            'price': float(pair.get('priceUsd') or 0),
            'liq': liq,
            'vol_5m': float((pair.get('volume') or {}).get('m5') or 0),
            'vol_1h': float((pair.get('volume') or {}).get('h1') or 0),
            'buys_5m': int((pair.get('txns') or {}).get('m5', {}).get('buys') or 0),
            'sells_5m': int((pair.get('txns') or {}).get('m5', {}).get('sells') or 0),
            'pair_address': pair.get('pairAddress', ''),
        }

    async def _fetch_single_latest(self, chain: str, address: str):
        """Fallback: endpoint تکی قدیمی (برای solana که v1 خالی برمی‌گرداند)"""
        url = f"https://api.dexscreener.com/latest/dex/tokens/{address}"
        try:
            resp = await self.client.get(url)
            resp.raise_for_status()
            data = resp.json()
            best = None
            for pair in (data.get('pairs') or []):
                entry = self._pair_entry(chain, pair)
                if entry and (best is None or entry[1]['liq'] > best[1]['liq']):
                    best = entry
            return best
        except Exception as e:
            logger.warning(f"⚠️ latest-endpoint fallback failed for {address[:12]}: {e}")
            return None

    async def fetch_and_save_prices(self, due_tokens):
        if not due_tokens:
            logger.info("No tokens due for price tracking.")
            return 0, 0, 0

        chains = {}
        for t in due_tokens:
            chains.setdefault(t['chain_id'].lower(), []).append(t)

        total_success = total_fail = total_no_price = 0
        now = datetime.now(timezone.utc)

        for chain, tokens in chains.items():
            dex_chain = CHAIN_MAP.get(chain, chain)
            addresses = [t['token_address'] for t in tokens]
            req_addresses = addresses if chain == 'solana' else [a.lower() for a in addresses]

            for i in range(0, len(req_addresses), 30):
                batch_addrs = req_addresses[i:i+30]
                batch_tokens = tokens[i:i+30]
                scheduled_at = datetime.now(timezone.utc)
                price_map = {}

                # الف) تلاش با endpoint دسته‌ای v1
                try:
                    url = f"https://api.dexscreener.com/tokens/v1/{dex_chain}/{','.join(batch_addrs)}"
                    resp = await self.client.get(url)
                    resp.raise_for_status()
                    data = resp.json()
                    pairs_data = data if isinstance(data, list) else (data.get('pairs') or [])
                    for pair in pairs_data:
                        entry = self._pair_entry(chain, pair)
                        if entry:
                            base_addr, info = entry
                            if base_addr not in price_map or info['liq'] > price_map[base_addr]['liq']:
                                price_map[base_addr] = info
                except Exception as e:
                    logger.error(f"❌ v1 batch error ({chain}): {e}")
                    total_fail += len(batch_tokens)

                # ب) fallback برای توکن‌های جامانده (مخصوصاً solana)
                missing = [
                    t for t in batch_tokens
                    if (t['token_address'] if chain == 'solana' else t['token_address'].lower()) not in price_map
                ]
                for t in missing:
                    got = await self._fetch_single_latest(chain, t['token_address'])
                    if got:
                        key = t['token_address'] if chain == 'solana' else t['token_address'].lower()
                        price_map[key] = got[1]

                # ج) ذخیره تیک‌ها
                saved = 0
                for token in batch_tokens:
                    addr_key = token['token_address'] if chain == 'solana' else token['token_address'].lower()
                    p = price_map.get(addr_key)

                    pair_id = None
                    if p and p.get('pair_address'):
                        pq = select(Pair).where(
                            Pair.token_id == token['token_id'],
                            Pair.pair_address == p['pair_address'],
                        )
                        pair_obj = (await self.session.execute(pq)).scalar_one_or_none()
                        pair_id = pair_obj.pair_id if pair_obj else None

                    if p:
                        tick = PriceTick(
                            token_id=token['token_id'], pair_id=pair_id,
                            decision_id=token['decision_id'],
                            scheduled_at=scheduled_at, observed_at=now, stored_at=now,
                            price_usd=p['price'], liquidity_usd=p['liq'],
                            volume_5m=p['vol_5m'], volume_1h=p['vol_1h'],
                            buys_5m=p['buys_5m'], sells_5m=p['sells_5m'],
                            source='dexscreener_batch_v1', observation_status='OK',
                        )
                        saved += 1
                    else:
                        tick = PriceTick(
                            token_id=token['token_id'], pair_id=pair_id,
                            decision_id=token['decision_id'],
                            scheduled_at=scheduled_at, observed_at=now, stored_at=now,
                            source='dexscreener_batch_v1', observation_status='NO_PRICE',
                        )
                        total_no_price += 1
                    self.session.add(tick)

                try:
                    await self.session.commit()
                    total_success += saved
                    logger.info(f"✅ Saved {saved} price ticks for {chain} batch {i//30 + 1} (fallback_used={len(missing)})")
                except Exception as e:
                    logger.error(f"❌ commit error ({chain}): {e}")
                    await self.session.rollback()
                    total_fail += len(batch_tokens)

        return total_success, total_fail, total_no_price