# src/security/key_pool.py
import logging
import os
import time
from typing import Optional
from datetime import datetime, timezone

logger = logging.getLogger(__name__)

class HeliusKeyPool:
    """
    مدیریت استخر کلیدهای Helius با Round-Robin Rotation و Health Tracking
    """
    
    def __init__(self):
        # خواندن کلیدها از محیط (comma-separated)
        keys_str = os.getenv("HELIUS_API_KEYS", "")
        self.keys = [k.strip() for k in keys_str.split(',') if k.strip()]
        
        if not self.keys:
            # Fallback به تک کلید قدیمی
            single_key = os.getenv("HELIUS_API_KEY", "")
            if single_key:
                self.keys = [single_key]
        
        # State tracking
        self.current_index = 0
        self.key_health = {key: {'failures': 0, 'cooldown_until': 0} for key in self.keys}
        
        # Configuration
        self.max_failures_before_cooldown = 3  # بعد از ۳ خطا، کلید را موقتاً غیرفعال کن
        self.cooldown_seconds = 300  # ۵ دقیقه cooldown
        
        logger.info(f"🔑 Helius Key Pool initialized with {len(self.keys)} keys")
    
    def get_next_key(self) -> Optional[str]:
        """
        کلید بعدی را برمی‌گرداند (Round-Robin با skip کردن کلیدهای در cooldown)
        """
        if not self.keys:
            return None
        
        now = time.time()
        attempts = 0
        
        while attempts < len(self.keys):
            key = self.keys[self.current_index]
            self.current_index = (self.current_index + 1) % len(self.keys)
            
            # چک کردن اینکه آیا کلید در cooldown است
            health = self.key_health[key]
            if health['cooldown_until'] > now:
                # کلید در cooldown است، رد شو
                attempts += 1
                continue
            
            # کلید سالم است
            return key
        
        # همه کلیدها در cooldown هستند
        logger.warning("⚠️ All Helius keys are in cooldown")
        return None
    
    def report_success(self, key: str):
        """
        گزارش موفقیت: ریست کردن شمارنده failures
        """
        if key in self.key_health:
            self.key_health[key]['failures'] = 0
    
    def report_failure(self, key: str, error_type: str = "unknown"):
        """
        گزارش شکست: افزایش شمارنده و احتمالاً فعال کردن cooldown
        """
        if key not in self.key_health:
            return
        
        health = self.key_health[key]
        health['failures'] += 1
        
        logger.warning(f"⚠️ Helius key {key[:8]}... failed ({health['failures']}/{self.max_failures_before_cooldown}): {error_type}")
        
        # اگر تعداد failures از حد مجاز گذشت، cooldown فعال کن
        if health['failures'] >= self.max_failures_before_cooldown:
            cooldown_until = time.time() + self.cooldown_seconds
            health['cooldown_until'] = cooldown_until
            logger.error(f"🚫 Helius key {key[:8]}... put in cooldown for {self.cooldown_seconds}s")
    
    @property
    def has_available_keys(self) -> bool:
        """
        آیا حداقل یک کلید سالم (خارج از cooldown) وجود دارد؟
        """
        now = time.time()
        return any(h['cooldown_until'] <= now for h in self.key_health.values())