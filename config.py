# config.py
import os
from dotenv import load_dotenv
from typing import List

# Load environment variables
load_dotenv()


class Settings:
    """Central configuration for coin_one project"""
    
    # Database
    # ✅ اصلاح: Fail-fast اگر DATABASE_URL نبود (جلوگیری از SQLite fallback)
    DATABASE_URL = os.getenv("DATABASE_URL")
    if not DATABASE_URL:
        raise RuntimeError(
            "DATABASE_URL environment variable is required. "
            "Refusing to start without explicit database configuration."
        )
    
    # APIs
    DEXSCREENER_BASE_URL: str = os.getenv(
        "DEXSCREENER_BASE_URL",
        "https://api.dexscreener.com"
    )
    GOPLUS_BASE_URL: str = os.getenv(
        "GOPLUS_BASE_URL",
        "https://api.gopluslabs.io/api/v1"
    )
    
    # Bale Bot
    BALE_BOT_TOKEN: str = os.getenv("BALE_BOT_TOKEN", "")
    BALE_CHAT_ID: str = os.getenv("BALE_CHAT_ID", "")
    
    # Tracking Intervals (in minutes) - Based on MOSS v1
    @property
    def TRACKING_INTERVALS_MINUTES(self) -> List[int]:
        intervals_str = os.getenv(
            "TRACKING_INTERVALS",
            "1,3,5,15,30,60,240,720,1440,2880"
        )
        return [int(x.strip()) for x in intervals_str.split(",")]
    
    # Slippage Simulation Sizes (in USD) - Based on ChatGPT suggestion
    @property
    def SLIPPAGE_SIZES_USD(self) -> List[float]:
        sizes_str = os.getenv("SLIPPAGE_SIZES", "50,500,2000")
        return [float(x.strip()) for x in sizes_str.split(",")]
    
    # Security Filters (Initial values - will be validated with data)
    MIN_TVL_USD: float = 3000.0
    MAX_BUY_TAX_PERCENT: float = 5.0
    MAX_SELL_TAX_PERCENT: float = 5.0
    MIN_HOLDER_COUNT: int = 3
    MAX_TOP10_HOLDER_PERCENT: float = 35.0
    MIN_PAIR_AGE_MINUTES: float = 10.0
    
    # Tracking Duration
    MAX_TRACKING_HOURS: int = 48


# Create global settings instance
settings = Settings()