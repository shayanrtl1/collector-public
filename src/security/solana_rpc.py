# src/security/solana_rpc.py
import logging
import os
import httpx
from datetime import datetime, timezone
from .base import SecurityField, FieldStatus

logger = logging.getLogger(__name__)

# ریسک‌های Token-2022 که باید دیده شوند
RISK_EXTENSIONS = (
    "transferFeeConfig", "transferHook", "permanentDelegate",
    "defaultAccountState", "nonTransferable", "pausable",
)


class SolanaRpcProvider:
    def __init__(self):
        self.rpc_url = os.getenv("SOLANA_RPC_URL", "https://api.mainnet-beta.solana.com")
        self.client = httpx.AsyncClient(timeout=10.0)

    async def get_mint_authority(self, token_address: str) -> SecurityField:
        """
        Mint/Freeze Authority + Token-2022 extension visibility.
        INSTRUMENTATION ONLY: existing keys unchanged; extra keys are additive.
        """
        now = datetime.now(timezone.utc)
        try:
            payload = {
                "jsonrpc": "2.0", "id": 1,
                "method": "getAccountInfo",
                "params": [token_address, {"encoding": "jsonParsed"}],
            }
            response = await self.client.post(self.rpc_url, json=payload)
            response.raise_for_status()
            data = response.json()

            result = data.get("result")
            if not result or not result.get("value"):
                return SecurityField(
                    value=None, status=FieldStatus.UNKNOWN, source="solana_rpc",
                    observed_at=now, error_code="ACCOUNT_NOT_FOUND",
                )

            account_data = result["value"].get("data", {})
            parsed_info = account_data.get("parsed", {}).get("info", {})
            program = account_data.get("program")

            mint_authority = parsed_info.get("mintAuthority")
            freeze_authority = parsed_info.get("freezeAuthority")
            has_mint_risk = mint_authority is not None
            has_freeze_risk = freeze_authority is not None

            # ---- additive: extension visibility ----
            ext_map = {}
            for e in (parsed_info.get("extensions") or []):
                name = e.get("extension")
                if name:
                    ext_map[name] = e.get("state") or {}

            fee_cfg = ext_map.get("transferFeeConfig") or {}
            newer = fee_cfg.get("newerTransferFee") or {}
            older = fee_cfg.get("olderTransferFee") or {}
            fee_bps = newer.get("transferFeeBasisPoints",
                                older.get("transferFeeBasisPoints"))
            fee_max = newer.get("maximumFee", older.get("maximumFee"))

            default_state = (ext_map.get("defaultAccountState") or {}).get("accountState")
            pausable_state = ext_map.get("pausable") or {}

            return SecurityField(
                value={
                    # --- existing keys: UNCHANGED ---
                    "has_mint_authority": has_mint_risk,
                    "has_freeze_authority": has_freeze_risk,
                    "mint_authority_address": mint_authority,
                    "freeze_authority_address": freeze_authority,
                    # --- additive instrumentation ---
                    "token_program": program,
                    "is_token_2022": program == "spl-token-2022",
                    "decimals": parsed_info.get("decimals"),
                    "supply_raw": parsed_info.get("supply"),
                    "extensions_present": sorted(ext_map.keys()),
                    "risk_extensions_present": [k for k in RISK_EXTENSIONS if k in ext_map],
                    "transfer_fee_bps": fee_bps,
                    "transfer_fee_max_raw": fee_max,
                    "has_transfer_hook": "transferHook" in ext_map,
                    "has_permanent_delegate": "permanentDelegate" in ext_map,
                    "default_account_state": default_state,
                    "is_non_transferable": "nonTransferable" in ext_map,
                    "is_pausable": "pausable" in ext_map,
                    "is_paused": pausable_state.get("paused"),
                },
                status=FieldStatus.OK,
                source="solana_rpc",
                observed_at=now,
                metadata={"program": program},
            )

        except Exception as e:
            logger.error(f"Solana RPC Error for {token_address}: {e}")
            return SecurityField(
                value=None, status=FieldStatus.ERROR, source="solana_rpc",
                observed_at=now, error_code=str(e),
            )