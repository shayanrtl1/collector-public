# src/scanner/goplus.py
import httpx
import logging
from typing import Optional, Dict, Any

logger = logging.getLogger(__name__)

class GoPlusSecurity:
    def __init__(self):
        self.base_url = "https://api.gopluslabs.io/api/v1"
        self.chain_map = {
            'ethereum': '1', 'bsc': '56', 'polygon': '137',
            'arbitrum': '42161', 'avalanche': '43114', 'fantom': '250',
            'optimism': '10', 'base': '8453', 'cronos': '25',
            'linea': '59144', 'zksync': '324', 'sui': 'sui', 'solana': 'solana'
        }
    
    async def check_security(self, chain: str, token_address: str) -> Dict[str, Any]:
        """
        بررسی امنیت توکن.
        🆕 اگر داده موجود نیست، holder_count = None برمی‌گرداند.
        """
        chain_id = self.chain_map.get(chain.lower())
        if not chain_id:
            return {"error": "Unsupported chain", "holder_count": None}
        
        url = f"{self.base_url}/token_security/{chain_id}"
        if chain.lower() == 'solana':
            url = f"{self.base_url}/solana/token_security"
        elif chain.lower() == 'sui':
            url = f"{self.base_url}/sui/token_security"
        
        params = {"contract_addresses": token_address}
        
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                response = await client.get(url, params=params)
                response.raise_for_status()
                data = response.json()
                
                if data.get("code") != 1 or not data.get("result"):
                    logger.warning(f"⚠️ GoPlus API error: {data.get('message', 'Unknown')}")
                    return {
                        "error": data.get("message", "API error"),
                        "holder_count": None,  # 🆕 NULL به جای 0
                        "holder_data_status": "ERROR",
                        "holder_data_source": "goplus"
                    }
                
                result = data["result"]
                token_info = result.get(token_address) or result.get(token_address.lower())
                
                if not token_info:
                    # تلاش برای پیدا کردن با اولین کلید
                    if len(result) == 1:
                        token_info = list(result.values())[0]
                    else:
                        return {
                            "error": "Token not found in response",
                            "holder_count": None,
                            "holder_data_status": "MISSING",
                            "holder_data_source": "goplus"
                        }
                
                # استخراج holder_count
                raw_holder_count = token_info.get("holder_count")
                holders_array = token_info.get("holders", [])
                
                holder_count = None
                holder_data_status = "MISSING"
                
                if raw_holder_count is not None and raw_holder_count != "" and raw_holder_count != "0":
                    try:
                        holder_count = int(raw_holder_count)
                        holder_data_status = "COMPLETE"
                    except (ValueError, TypeError):
                        pass
                elif len(holders_array) > 0:
                    holder_count = len(holders_array)
                    holder_data_status = "PARTIAL"
                
                # استخراج top 10 concentration
                top10_pct = None
                if holders_array:
                    # فیلتر کردن safe holders
                    safe_keywords = ['burn', 'lock', 'pool', 'amm', 'dex', 'raydium', 'orca', 'meteora', 'pump.fun', 'program', 'vault']
                    unsafe_holders = [
                        h for h in holders_array
                        if not (h.get('is_locked') == "1" or 
                                any(kw in (h.get('tag', '')).lower() for kw in safe_keywords))
                    ]
                    if unsafe_holders:
                        top10_pct = sum(float(h.get('percent', 0)) for h in unsafe_holders[:10]) * 100
                    else:
                        top10_pct = 0.0
                
                return {
                    "is_honeypot": token_info.get("is_honeypot") == "1",
                    "buy_tax": float(token_info.get("buy_tax", 0) or 0),
                    "sell_tax": float(token_info.get("sell_tax", 0) or 0),
                    "holder_count": holder_count,  # 🆕 می‌تواند None باشد
                    "top10_holders_pct": top10_pct,
                    "holder_data_status": holder_data_status,
                    "holder_data_source": "goplus",
                    "raw_data": token_info
                }
                
        except httpx.TimeoutException:
            logger.warning(f"⚠️ GoPlus timeout for {token_address[:12]}")
            return {
                "error": "Timeout",
                "holder_count": None,
                "holder_data_status": "ERROR",
                "holder_data_source": "goplus"
            }
        except Exception as e:
            logger.error(f"❌ GoPlus exception: {e}")
            return {
                "error": str(e),
                "holder_count": None,
                "holder_data_status": "ERROR",
                "holder_data_source": "goplus"
            }