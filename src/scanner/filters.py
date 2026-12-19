# src/scanner/filters.py
import logging
from datetime import datetime, timezone
from typing import Dict, Any, List, Tuple

# Import types from security base
from src.security.base import SecuritySnapshot, FieldStatus

logger = logging.getLogger(__name__)

class SecurityFilters:
    # آستانه‌های فعلی (بدون تغییر تا زمان داشتن outcome)
    CONFIG = {
        "MIN_TVL": 3000,
        "MAX_BUY_TAX": 5,
        "MAX_SELL_TAX": 5,
        "MAX_PUMP_1H": 300,
        "MAX_DUMP_1H": -40,
        "MIN_HOLDER_COUNT": 3,
        "MAX_TOP10_HOLDER_PERCENT": 35,
        "MIN_PAIR_AGE_MINUTES": 10
    }
    
    @classmethod
    def apply_filters(cls, token_data: Dict[str, Any], security_snapshot: SecuritySnapshot) -> Tuple[str, List[str], Dict[str, Any]]:
        """
        اعمال فیلترها با استفاده از SecuritySnapshot
        🆕 منطق: اگر داده UNKNOWN/ERROR باشد، فیلتر سخت اعمال نمی‌شود (جلوگیری از رد کورکورانه)
        """
        reject_reasons = []
        metadata = {
            "data_quality_status": security_snapshot.data_quality_status,
            "evaluation_stage": "HARD_FILTERS"
        }
        
        # استخراج داده‌های بازار
        price_usd = float(token_data.get('priceUsd', 0) or 0)
        tvl = float(token_data.get('liquidityUsd', 0) or 0)
        price_change_1h = float(token_data.get('priceChange1h', 0) or 0)
        pair_created_at = token_data.get('pairCreatedAt', 0)
        
        # محاسبه سن pair
        pair_age_minutes = None
        if pair_created_at and pair_created_at > 0:
            pair_age_minutes = (datetime.now(timezone.utc).timestamp() * 1000 - pair_created_at) / 60000
        
        # ==========================================
        # 🛡️ فیلترهای Hard (Safety) - مبتنی بر داده‌های بازار
        # ==========================================
        
        if price_usd <= 0:
            reject_reasons.append("INVALID_PRICE")
        
        if tvl < cls.CONFIG["MIN_TVL"]:
            reject_reasons.append(f"LOW_TVL_(${tvl:.0f})")
        
        if price_change_1h > cls.CONFIG["MAX_PUMP_1H"]:
            reject_reasons.append(f"OVERPUMPED_1H_({price_change_1h:.0f}%)")
        elif price_change_1h < cls.CONFIG["MAX_DUMP_1H"]:
            reject_reasons.append(f"HEAVY_DUMP_1H_({price_change_1h:.0f}%)")
        
        if pair_age_minutes is not None and pair_age_minutes < cls.CONFIG["MIN_PAIR_AGE_MINUTES"]:
            reject_reasons.append(f"PAIR_TOO_NEW_({pair_age_minutes:.1f}min)")

        # ==========================================
        # 🔐 فیلترهای امنیتی - مبتنی بر SecuritySnapshot
        # ==========================================
        
        # 1. Honeypot
        honeypot_field = security_snapshot.get('is_honeypot')
        if honeypot_field.is_usable_for_hard_filter and honeypot_field.value is True:
            reject_reasons.append("HONEYPOT_DETECTED")
            
        # 2. Mint Authority (Risk Flag)
        mint_auth_field = security_snapshot.get('mint_authority')
        if mint_auth_field.is_usable_for_hard_filter and mint_auth_field.value:
            if mint_auth_field.value.get('has_mint_authority'):
                reject_reasons.append("MINT_AUTHORITY_ACTIVE")
            if mint_auth_field.value.get('has_freeze_authority'):
                reject_reasons.append("FREEZE_AUTHORITY_ACTIVE")

        # 3. Tax
        buy_tax_field = security_snapshot.get('buy_tax')
        sell_tax_field = security_snapshot.get('sell_tax')
        
        if buy_tax_field.is_usable_for_hard_filter and sell_tax_field.is_usable_for_hard_filter:
            buy_tax = float(buy_tax_field.value or 0) * 100
            sell_tax = float(sell_tax_field.value or 0) * 100
            if buy_tax > cls.CONFIG["MAX_BUY_TAX"] or sell_tax > cls.CONFIG["MAX_SELL_TAX"]:
                reject_reasons.append(f"HIGH_TAX_(Buy:{buy_tax:.1f}%_Sell:{sell_tax:.1f}%)")
        else:
            # اگر داده tax نداریم، کیفیت داده پایین می‌آید ولی رد نمی‌کنیم (مگر اینکه سیاست سخت‌گیرانه بخواهیم)
            if metadata["data_quality_status"] == "COMPLETE":
                metadata["data_quality_status"] = "PARTIAL"

        # 4. Holder Count (حیاتی برای سولانا)
        holder_field = security_snapshot.get('holder_count')
        
        if holder_field.is_usable_for_hard_filter:
            # داده معتبر است (OK)
            h_count_val = holder_field.value
            h_count = h_count_val.get('holder_count') if isinstance(h_count_val, dict) else h_count_val
            
            if h_count is not None and h_count < cls.CONFIG["MIN_HOLDER_COUNT"]:
                reject_reasons.append(f"LOW_HOLDER_COUNT_({h_count})")
        else:
            # داده نامعتبر است (UNKNOWN, ERROR, PARTIAL)
            # ✅ اینجا جادوی P1-A رخ می‌دهد: ما توکن را REJECTED نمی‌کنیم!
            # فقط وضعیت کیفیت داده را پایین می‌آوریم تا بعداً UNVERIFIED شود.
            if metadata["data_quality_status"] == "COMPLETE":
                metadata["data_quality_status"] = "MISSING_CRITICAL_DATA"

        # 5. Top 10 Concentration
        top10_field = security_snapshot.get('top10_holders_pct')
        if top10_field.is_usable_for_hard_filter:
            top10_pct = float(top10_field.value or 0)
            if top10_pct > cls.CONFIG["MAX_TOP10_HOLDER_PERCENT"]:
                reject_reasons.append(f"HIGH_CONCENTRATION_({top10_pct:.1f}%)")

        # ==========================================
        # 🎯 تعیین وضعیت نهایی
        # ==========================================
        
        if len(reject_reasons) > 0:
            status = "REJECTED"
        elif metadata["data_quality_status"] in ["MISSING_CRITICAL_DATA", "PARTIAL", "SOURCE_ERROR"]:
            status = "UNVERIFIED"  # داده ناقص است، نمی‌توانیم تایید کنیم ولی رد هم نمی‌کنیم
        else:
            status = "APPROVED"
        
        # ساخت features_vector (فقط داده‌های عددی/منطقی)
        features = {
            "price_usd": price_usd,
            "tvl": tvl,
            "price_change_1h": price_change_1h,
            "pair_age_minutes": pair_age_minutes,
            "holder_count": holder_field.value.get('holder_count') if isinstance(holder_field.value, dict) else holder_field.value,
            "top10_pct": top10_field.value,
            "top10_pct_status": top10_field.status.value,
            "concentration_provenance": top10_field.metadata or None,
            "has_mint_auth": mint_auth_field.value.get('has_mint_authority') if mint_auth_field.value else None,
            "buy_tax": buy_tax_field.value,
            "sell_tax": sell_tax_field.value
        }
        
        return status, reject_reasons, {
            **metadata,
            "features": features,
            "holder_data_status": holder_field.status.value,
            "holder_data_source": holder_field.source,
            "pair_age_minutes": pair_age_minutes
        }