import httpx
import logging
from typing import List, Dict, Any, Optional
from config import settings

logger = logging.getLogger(__name__)

class DexScreenerScanner:
    """
    ماژول ارتباط با DexScreener API برای کشف توکن‌ها و استخرهای جدید
    """
    
    def __init__(self):
        # تایم‌اوت مناسب برای جلوگیری از هنگ کردن سیستم
        self.client = httpx.AsyncClient(timeout=15.0)
        self.base_url = settings.DEXSCREENER_BASE_URL
    
    async def get_latest_token_profiles(self) -> List[Dict[str, Any]]:
        """
        دریافت آخرین توکن‌های ثبت‌شده/پروموت‌شده در DexScreener
        این معادل همان "Get Crashed Tokens" در ورک‌فلو n8n است
        """
        try:
            url = f"{self.base_url}/token-profiles/latest/v1"
            response = await self.client.get(url)
            response.raise_for_status()
            
            data = response.json()
            
            # DexScreener معمولاً یک لیست برمی‌گرداند
            if isinstance(data, list):
                logger.info(f"✅ Fetched {len(data)} token profiles from DexScreener")
                return data
            return []
            
        except httpx.HTTPStatusError as e:
            logger.error(f"❌ HTTP error from DexScreener: {e.response.status_code}")
            return []
        except Exception as e:
            logger.error(f"❌ Error fetching token profiles: {e}")
            return []
    
    async def get_token_pairs(self, token_address: str) -> List[Dict[str, Any]]:
        """
        دریافت تمام استخرهای معاملاتی (Pairs) برای یک توکن خاص
        این معادل "Get Pair Details" در ورک‌فلو n8n است
        """
        try:
            url = f"{self.base_url}/latest/dex/tokens/{token_address}"
            response = await self.client.get(url)
            response.raise_for_status()
            
            data = response.json()
            pairs = data.get("pairs") or []
            
            if not pairs:
                logger.warning(f"⚠️ No pairs found for token {token_address}")
                return []
            
            return pairs
            
        except Exception as e:
            logger.error(f"❌ Error fetching pairs for {token_address}: {e}")
            return []
    
    def select_best_pair(self, pairs: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
        """
        انتخاب بهترین pair بر اساس نقدینگی
        (فعلاً همان منطق ساده n8n - بعداً با PairSelector Engine ارتقا می‌دهیم)
        """
        if not pairs:
            return None
            
        # فیلتر کردن pairهای بدون نقدینگی
        valid_pairs = [
            p for p in pairs 
            if p.get("liquidity") and p.get("liquidity", {}).get("usd", 0) > 0
        ]
        
        if not valid_pairs:
            return None
        
        # انتخاب pair با بیشترین نقدینگی
        best = max(
            valid_pairs, 
            key=lambda p: float(p.get("liquidity", {}).get("usd", 0))
        )
        return best
    
    async def close(self):
        """بستن اتصال HTTP"""
        await self.client.aclose()