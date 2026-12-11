# src/security/solana_rpc.py
import logging
import os
import httpx
from datetime import datetime, timezone
from .base import SecurityField, FieldStatus

logger = logging.getLogger(__name__)

class SolanaRpcProvider:
    def __init__(self):
        self.rpc_url = os.getenv("SOLANA_RPC_URL", "https://api.mainnet-beta.solana.com")
        self.client = httpx.AsyncClient(timeout=10.0)

    async def get_mint_authority(self, token_address: str) -> SecurityField:
        """
        بررسی Mint Authority و Freeze Authority از طریق getAccountInfo
        """
        now = datetime.now(timezone.utc)
        try:
            # درخواست JSON-RPC
            payload = {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "getAccountInfo",
                "params": [
                    token_address,
                    {"encoding": "jsonParsed"}
                ]
            }
            
            response = await self.client.post(self.rpc_url, json=payload)
            response.raise_for_status()
            data = response.json()
            
            result = data.get("result")
            if not result or not result.get("value"):
                return SecurityField(
                    value=None, 
                    status=FieldStatus.UNKNOWN, 
                    source="solana_rpc", 
                    observed_at=now,
                    error_code="ACCOUNT_NOT_FOUND"
                )
            
            account_data = result["value"].get("data", {})
            parsed_info = account_data.get("parsed", {}).get("info", {})
            
            # استخراج Authorityها
            mint_authority = parsed_info.get("mintAuthority")
            freeze_authority = parsed_info.get("freezeAuthority")
            
            # اگر Authority وجود داشته باشد، یعنی توکن قابل چاپ یا فریز است (ریسک)
            # مقدار True یعنی ریسک exists، False یعنی ریسک不存在 (Renounced)
            has_mint_risk = mint_authority is not None
            has_freeze_risk = freeze_authority is not None
            
            return SecurityField(
                value={
                    "has_mint_authority": has_mint_risk,
                    "has_freeze_authority": has_freeze_risk,
                    "mint_authority_address": mint_authority,
                    "freeze_authority_address": freeze_authority
                },
                status=FieldStatus.OK,
                source="solana_rpc",
                observed_at=now,
                metadata={"program": account_data.get("program")}
            )
            
        except Exception as e:
            logger.error(f"Solana RPC Error for {token_address}: {e}")
            return SecurityField(
                value=None, 
                status=FieldStatus.ERROR, 
                source="solana_rpc", 
                observed_at=now,
                error_code=str(e)
            )