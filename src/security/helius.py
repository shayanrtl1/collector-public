# src/security/helius.py
import logging
import httpx
from datetime import datetime, timezone
from .base import SecurityField, FieldStatus
from .key_pool import HeliusKeyPool

logger = logging.getLogger(__name__)


class HeliusValidationError(Exception):
    """Ù…Ø´Ú©Ù„ Ø§Ø² Ø¯Ø§Ø¯Ù‡ Ø§Ø³Øª Ù†Ù‡ Ú©Ù„ÛŒØ¯: Ù…Ø«Ù„Ø§Ù‹ mint Ù‡Ù†ÙˆØ² Ø±ÙˆÛŒ Ú†ÛŒÙ† Ù‚Ø§Ø¨Ù„ Ø®ÙˆØ§Ù†Ø¯Ù† Ù†ÛŒØ³Øª"""


class HeliusKeyError(Exception):
    """Ù…Ø´Ú©Ù„ Ø§Ø² Ú©Ù„ÛŒØ¯/Ø³Ø±ÙˆÛŒØ³ Ø§Ø³Øª: rate limitØŒ authØŒ Ø®Ø·Ø§ÛŒ Ø³Ø±ÙˆØ±"""


class HeliusProvider:
    def __init__(self):
        self.key_pool = HeliusKeyPool()
        self.client = httpx.AsyncClient(timeout=15.0)

    async def _fetch_holder_pages(self, base_url: str, token_address: str) -> dict:
        """
        ÙˆØ§Ú©Ø´ÛŒ ØµÙØ­Ù‡â€ŒØ¨Ù†Ø¯ÛŒâ€ŒØ´Ø¯Ù‡ Ø­Ø³Ø§Ø¨â€ŒÙ‡Ø§ÛŒ ØªÙˆÚ©Ù† Ùˆ ØªØ¬Ù…ÛŒØ¹ Ù…Ø§Ù„Ú©Ø§Ù† ÛŒÚ©ØªØ§.
        Ø§Ø³ØªØ«Ù†Ø§Ù‡Ø§ÛŒ Ù…ØªÙ…Ø§ÛŒØ² Ù¾Ø±ØªØ§Ø¨ Ù…ÛŒâ€ŒÚ©Ù†Ø¯ ØªØ§ Ù„Ø§ÛŒÙ‡ Ø¨Ø§Ù„Ø§ Ø¯Ø±Ø³Øª ØªØµÙ…ÛŒÙ… Ø¨Ú¯ÛŒØ±Ø¯.
        """
        unique_owners = set()
        total_accounts = 0
        cursor = None
        pages_fetched = 0
        max_pages = 10

        while pages_fetched < max_pages:
            payload = {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "getTokenAccounts",
                "params": {"mint": token_address, "limit": 1000, "cursor": cursor},
            }

            response = await self.client.post(base_url, json=payload)

            # Ø®Ø·Ø§Ù‡Ø§ÛŒ Ù…Ø±Ø¨ÙˆØ· Ø¨Ù‡ Ú©Ù„ÛŒØ¯/Ø³Ø±ÙˆÛŒØ³
            if response.status_code in (401, 403, 429, 500, 502, 503, 504):
                raise HeliusKeyError(f"http_{response.status_code}")

            response.raise_for_status()
            data = response.json()

            if "error" in data:
                msg = str(data["error"].get("message", "unknown"))
                low = msg.lower()
                # Ø®Ø·Ø§ÛŒ Ø¯Ø§Ø¯Ù‡: mint Ù†Ø§Ù…Ø¹ØªØ¨Ø±/Ù‡Ù†ÙˆØ² deploy Ù†Ø´Ø¯Ù‡ -> ØªÙ‚ØµÛŒØ± Ú©Ù„ÛŒØ¯ Ù†ÛŒØ³Øª
                if "invalid pubkey" in low or "validation" in low or "not found" in low:
                    raise HeliusValidationError(msg)
                # Ø¨Ù‚ÛŒÙ‡ Ø®Ø·Ø§Ù‡Ø§ÛŒ RPC -> Ù…Ø´Ú©Ù„ Ø³Ø±ÙˆÛŒØ³ØŒ Ú©Ù„ÛŒØ¯ Ø¨Ø¹Ø¯ÛŒ Ø±Ø§ Ø§Ù…ØªØ­Ø§Ù† Ú©Ù†
                raise HeliusKeyError(f"rpc_error: {msg}")

            result = data.get("result") or {}
            accounts = result.get("token_accounts") or []

            # mint Ù…Ø¹ØªØ¨Ø± Ø§Ø³Øª ÙˆÙ„ÛŒ Ù‡ÛŒÚ† Ø­Ø³Ø§Ø¨ Ø¨Ø§ Ù…ÙˆØ¬ÙˆØ¯ÛŒ Ù†Ø¯Ø§Ø±Ø¯
            if not accounts and pages_fetched == 0:
                return {
                    "holder_count": 0,
                    "total_accounts": 0,
                    "pages_fetched": 0,
                    "complete": True,
                }

            for acc in accounts:
                try:
                    amount = float(acc.get("amount", 0))
                except (TypeError, ValueError):
                    amount = 0.0
                # Ø­Ø³Ø§Ø¨â€ŒÙ‡Ø§ÛŒ Ø¨Ø§ Ù…ÙˆØ¬ÙˆØ¯ÛŒ ØµÙØ± Ù‡ÙˆÙ„Ø¯Ø± ÙØ¹Ø§Ù„ Ù†ÛŒØ³ØªÙ†Ø¯
                if amount > 0:
                    owner = acc.get("owner")
                    if owner:
                        unique_owners.add(owner)

            total_accounts += len(accounts)
            cursor = result.get("cursor")
            pages_fetched += 1

            if not cursor:
                break

        return {
            "holder_count": len(unique_owners),
            "total_accounts": total_accounts,
            "pages_fetched": pages_fetched,
            "complete": cursor is None,
        }

    async def get_holder_metrics(self, token_address: str) -> SecurityField:
        if not self.key_pool.has_available_keys:
            return SecurityField(
                value=None, status=FieldStatus.ERROR,
                source="helius", error_code="NO_AVAILABLE_KEYS",
            )

        now = datetime.now(timezone.utc)
        last_error = None

        for _ in range(len(self.key_pool.keys)):
            api_key = self.key_pool.get_next_key()
            if not api_key:
                break
            base_url = f"https://mainnet.helius-rpc.com/?api-key={api_key}"

            try:
                metrics = await self._fetch_holder_pages(base_url, token_address)

            except HeliusValidationError as e:
                # ðŸ›¡ï¸ Ø¯Ø§Ø¯Ù‡ Ù†Ø§Ù…Ø¹Ù„ÙˆÙ… = UNKNOWNØŒ Ù†Ù‡ ØµÙØ±. Ú©Ù„ÛŒØ¯ Ù‡Ù… Ù…Ù‚ØµØ± Ù†ÛŒØ³Øª.
                logger.info(f"â„¹ï¸ Helius: mint not readable yet for {token_address[:16]}: {e}")
                return SecurityField(
                    value=None,
                    status=FieldStatus.UNKNOWN,
                    source="helius",
                    observed_at=now,
                    error_code="MINT_NOT_READABLE",
                    metadata={"detail": str(e)[:200]},
                )

            except HeliusKeyError as e:
                logger.warning(f"âš ï¸ Helius key issue ({api_key[:8]}...): {e}")
                self.key_pool.report_failure(api_key, str(e))
                last_error = str(e)
                continue

            except httpx.HTTPError as e:
                logger.warning(f"âš ï¸ Helius network error ({api_key[:8]}...): {e}")
                self.key_pool.report_failure(api_key, f"net:{type(e).__name__}")
                last_error = str(e)
                continue

            except Exception as e:
                logger.error(f"âŒ Helius unexpected error ({api_key[:8]}...): {e}")
                self.key_pool.report_failure(api_key, str(e))
                last_error = str(e)
                continue

            # âœ… Ù…ÙˆÙÙ‚ÛŒØª
            self.key_pool.report_success(api_key)
            status = FieldStatus.OK if metrics["complete"] else FieldStatus.PARTIAL
            return SecurityField(
                value={
                    "holder_count": metrics["holder_count"],
                    "total_accounts": metrics["total_accounts"],
                    "pages_fetched": metrics["pages_fetched"],
                    "is_complete": metrics["complete"],
                },
                status=status,
                source="helius",
                observed_at=now,
            )

        return SecurityField(
            value=None,
            status=FieldStatus.ERROR,
            source="helius",
            observed_at=now,
            error_code="ALL_KEYS_FAILED",
            metadata={"last_error": (last_error or "")[:200]},
        )

    CONCENTRATION_ALGO_VERSION = "owner_agg_v1"
    SYSTEM_PROGRAM = "11111111111111111111111111111111"
    # Ù‡Ø± ÙˆØ±ÙˆØ¯ÛŒ Ø¨Ø§ÛŒØ¯ Ù…Ù†Ø¨Ø¹ Ù…Ø³ØªÙ†Ø¯ Ø¯Ø§Ø´ØªÙ‡ Ø¨Ø§Ø´Ø¯Ø› Ø­Ø¯Ø³ Ù…Ù…Ù†ÙˆØ¹
    KNOWN_INFRA_OWNERS = {
        "5Q544fKrFoe6tsEbD7S8EmxGTJYAKtTVhAW5Q5pge4j1": "RAYDIUM_AMM_V4_AUTHORITY",
        "1nc1nerator11111111111111111111111111111111": "INCINERATOR_BURN",
    }
    _owner_class_cache: dict = {}

    async def _classify_owners(self, base_url: str, owners: list) -> dict:
        """Ø¨Ø±Ø§ÛŒ Ù‡Ø± owner: (is_infra, reason). ÙÙ‚Ø· Ø´ÙˆØ§Ù‡Ø¯ØŒ Ø¨Ø¯ÙˆÙ† Ø­Ø¯Ø³."""
        out = {}
        todo = []
        for o in owners:
            if o in self.KNOWN_INFRA_OWNERS:
                out[o] = (True, self.KNOWN_INFRA_OWNERS[o])
            elif o in self._owner_class_cache:
                out[o] = self._owner_class_cache[o]
            else:
                todo.append(o)
        if todo:
            try:
                payload = {"jsonrpc": "2.0", "id": 1,
                           "method": "getMultipleAccounts",
                           "params": [todo[:100], {"encoding": "jsonParsed"}]}
                r = await self.client.post(base_url, json=payload)
                vals = ((r.json().get("result") or {}).get("value")) or []
                for o, acct in zip(todo[:100], vals):
                    if not acct:
                        res = (False, None)
                    else:
                        prog = acct.get("owner") or ""
                        # PDA Ø¨Ø§ state â‡’ Ø¨Ø±Ù†Ø§Ù…Ù‡â€ŒØ§ÛŒ (bonding curve / vault authority)
                        res = (True, "PROGRAM_OWNED_PDA") if prog != self.SYSTEM_PROGRAM else (False, None)
                    self._owner_class_cache[o] = res
                    out[o] = res
            except Exception as e:
                logger.warning(f"âš ï¸ owner classification failed: {e}")
                for o in todo:
                    out[o] = (False, "CLASSIFICATION_FAILED")
        return out

    async def get_holder_concentration(self, token_address: str,
                                       pair_address: str | None = None) -> SecurityField:
        """
        Ù…Ø®Ø±Ø¬ ØµØ±ÛŒØ­: total_held = Ù…Ø¬Ù…ÙˆØ¹ Ù…ÙˆØ¬ÙˆØ¯ÛŒ Ù‡Ù…Ù‡Ù” token accountÙ‡Ø§ÛŒ Ø¯Ø§Ø±Ø§ÛŒ Ù…ÙˆØ¬ÙˆØ¯ÛŒ.
        raw Ùˆ adjusted Ø¬Ø¯Ø§ Ø«Ø¨Øª Ù…ÛŒâ€ŒØ´ÙˆÙ†Ø¯. Ø§Ú¯Ø± pagination Ù†Ø§Ù‚Øµ Ø¨ÙˆØ¯ØŒ Ù‡ÛŒÚ† Ø¯Ø±ØµØ¯ÛŒ ØªÙˆÙ„ÛŒØ¯ Ù†Ù…ÛŒâ€ŒØ´ÙˆØ¯.
        """
        if not self.key_pool.has_available_keys:
            return SecurityField(value=None, status=FieldStatus.ERROR,
                                 source="helius", error_code="NO_AVAILABLE_KEYS")
        now = datetime.now(timezone.utc)
        last_error = None

        for _ in range(len(self.key_pool.keys)):
            api_key = self.key_pool.get_next_key()
            if not api_key:
                break
            base_url = f"https://mainnet.helius-rpc.com/?api-key={api_key}"
            try:
                per_owner, total_held = {}, 0.0
                cursor, pages, max_pages = None, 0, 20
                while pages < max_pages:
                    payload = {"jsonrpc": "2.0", "id": 1, "method": "getTokenAccounts",
                               "params": {"mint": token_address, "limit": 1000, "cursor": cursor}}
                    resp = await self.client.post(base_url, json=payload)
                    if resp.status_code in (401, 403, 429, 500, 502, 503, 504):
                        raise HeliusKeyError(f"http_{resp.status_code}")
                    resp.raise_for_status()
                    data = resp.json()
                    if "error" in data:
                        msg = str(data["error"].get("message", "")).lower()
                        if any(k in msg for k in ("invalid pubkey", "validation", "not found")):
                            raise HeliusValidationError(msg)
                        raise HeliusKeyError(f"rpc_error: {msg}")
                    result = data.get("result") or {}
                    accounts = result.get("token_accounts") or []
                    for acc in accounts:
                        try:
                            amt = float(acc.get("amount", 0))
                        except (TypeError, ValueError):
                            amt = 0.0
                        owner = acc.get("owner")
                        if amt > 0 and owner:
                            per_owner[owner] = per_owner.get(owner, 0.0) + amt
                            total_held += amt
                    cursor = result.get("cursor")
                    pages += 1
                    if not cursor:
                        break
                complete = cursor is None

                if total_held <= 0 or not per_owner:
                    return SecurityField(
                        value={"algo_version": self.CONCENTRATION_ALGO_VERSION,
                               "owner_count": len(per_owner), "total_held": total_held,
                               "raw_top10_pct": None, "adjusted_top10_pct": None,
                               "excluded_supply_pct": None, "excluded_accounts": [],
                               "denominator": "TOTAL_HELD_IN_TOKEN_ACCOUNTS",
                               "pages_fetched": pages, "is_complete": complete},
                        status=FieldStatus.UNKNOWN, source="helius", observed_at=now,
                        error_code="NO_FUNDED_ACCOUNTS")

                ranked = sorted(per_owner.items(), key=lambda kv: kv[1], reverse=True)
                raw_top10 = sum(a for _, a in ranked[:10]) / total_held * 100.0

                probe_owners = [o for o, _ in ranked[:20]]
                cls = await self._classify_owners(base_url, probe_owners)

                excluded, excluded_amt = [], 0.0
                for o, a in ranked[:20]:
                    is_infra, reason = cls.get(o, (False, None))
                    if pair_address and o == pair_address:
                        is_infra, reason = True, "POOL_AUTHORITY_MATCH"
                    if is_infra:
                        excluded.append({"owner": o, "amount": a,
                                         "pct_of_held": a / total_held * 100.0,
                                         "reason": reason})
                        excluded_amt += a

                eligible = [(o, a) for o, a in ranked
                            if o not in {e["owner"] for e in excluded}]
                eligible_held = total_held - excluded_amt
                adj = (sum(a for _, a in eligible[:10]) / eligible_held * 100.0
                       if eligible_held > 0 else None)

                return SecurityField(
                    value={
                        "algo_version": self.CONCENTRATION_ALGO_VERSION,
                        "owner_count": len(per_owner),
                        "eligible_owner_count": len(eligible),
                        "total_held": total_held,
                        "eligible_held": eligible_held,
                        "denominator": "TOTAL_HELD_IN_TOKEN_ACCOUNTS",
                        "raw_top10_pct": raw_top10 if complete else None,
                        "adjusted_top10_pct": adj if complete else None,
                        "excluded_supply_pct": excluded_amt / total_held * 100.0,
                        "excluded_accounts": excluded,
                        "top_holders": [{"owner": o, "pct": a / total_held * 100.0}
                                        for o, a in eligible[:10]],
                        "pages_fetched": pages,
                        "is_complete": complete,
                    },
                    status=FieldStatus.OK if complete else FieldStatus.PARTIAL,
                    source="helius", observed_at=now)

            except HeliusValidationError as e:
                return SecurityField(value=None, status=FieldStatus.UNKNOWN, source="helius",
                                     observed_at=now, error_code="MINT_NOT_READABLE",
                                     metadata={"detail": str(e)[:200]})
            except (HeliusKeyError, httpx.HTTPError) as e:
                self.key_pool.report_failure(api_key, str(e))
                last_error = str(e); continue
            except Exception as e:
                logger.error(f"âŒ concentration unexpected: {e}")
                self.key_pool.report_failure(api_key, f"unhandled:{type(e).__name__}")
                last_error = str(e); continue

        return SecurityField(value=None, status=FieldStatus.ERROR, source="helius",
                             observed_at=now, error_code="ALL_KEYS_FAILED",
                             metadata={"last_error": (last_error or "")[:200]})    
