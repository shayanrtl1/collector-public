# src/security/provider.py
import logging
from datetime import datetime, timezone
from .base import SecuritySnapshot, SecurityField, FieldStatus
from .solana_rpc import SolanaRpcProvider
from .helius import HeliusProvider
from ..scanner.goplus import GoPlusSecurity

logger = logging.getLogger(__name__)


class SecurityDataProvider:
    def __init__(self):
        self.solana_rpc = SolanaRpcProvider()
        self.helius = HeliusProvider()
        self.goplus = GoPlusSecurity()

    async def assess_security(self, chain: str, token_address: str,
                          pair_address: str | None = None) -> SecuritySnapshot:
        now = datetime.now(timezone.utc)
        snapshot = SecuritySnapshot(chain=chain, token_address=token_address, observed_at=now)

        # ==========================================
        # ۱. شبکه سولانا: Helius اولویت، GoPlus فال‌بک
        # ==========================================
        if chain.lower() == 'solana':
            # بررسی Mint/Freeze Authority از Solana RPC
            mint_field = await self.solana_rpc.get_mint_authority(token_address)
            snapshot.fields['mint_authority'] = mint_field

            # بررسی هولدرها: Helius اولویت دارد
            holder_field = await self.helius.get_holder_metrics(token_address)

            # 🛡️ منطق فال‌بک هوشمند:
            # - MINT_NOT_READABLE: mint هنوز قابل خواندن نیست → GoPlus هم همین مشکل را دارد، پس فال‌بک نکن
            # - ERROR (خطای سرویس، rate limit، etc): فال‌بک به GoPlus
            # - UNKNOWN (غیر از MINT_NOT_READABLE): فال‌بک به GoPlus
            # - OK یا PARTIAL: موفق بود، نیازی به فال‌بک نیست
            should_fallback = (
                holder_field.status == FieldStatus.ERROR
                or (
                    holder_field.status == FieldStatus.UNKNOWN
                    and holder_field.error_code != "MINT_NOT_READABLE"
                )
            )

            if should_fallback:
                logger.info(f"ℹ️ Helius unusable for {token_address[:16]}, falling back to GoPlus")
                goplus_data = await self.goplus.check_security(chain, token_address)

                # تبدیل خروجی GoPlus به SecurityField
                holder_field = SecurityField(
                    value={
                        "holder_count": goplus_data.get('holder_count'),
                        "top10_holders_pct": goplus_data.get('top10_holders_pct'),
                    },
                    status=FieldStatus.OK if goplus_data.get('holder_count') is not None else FieldStatus.UNKNOWN,
                    source="goplus",
                    observed_at=now,
                    error_code=goplus_data.get('error'),
                )

                # فیلدهای امنیتی دیگر از GoPlus
                snapshot.fields['is_honeypot'] = SecurityField(
                    value=goplus_data.get('is_honeypot'),
                    status=FieldStatus.OK if goplus_data.get('is_honeypot') is not None else FieldStatus.UNKNOWN,
                    source="goplus",
                    observed_at=now,
                )
                snapshot.fields['buy_tax'] = SecurityField(
                    value=goplus_data.get('buy_tax'),
                    status=FieldStatus.OK if goplus_data.get('buy_tax') is not None else FieldStatus.UNKNOWN,
                    source="goplus",
                    observed_at=now,
                )
                snapshot.fields['sell_tax'] = SecurityField(
                    value=goplus_data.get('sell_tax'),
                    status=FieldStatus.OK if goplus_data.get('sell_tax') is not None else FieldStatus.UNKNOWN,
                    source="goplus",
                    observed_at=now,
                )
                snapshot.fields['top10_holders_pct'] = SecurityField(
                    value=goplus_data.get('top10_holders_pct'),
                    status=FieldStatus.OK if goplus_data.get('top10_holders_pct') is not None else FieldStatus.UNKNOWN,
                    source="goplus",
                    observed_at=now,
                )

            snapshot.fields['holder_count'] = holder_field

            # ===== P0-08: owner-level concentration (evidence-based) =====
            conc = await self.helius.get_holder_concentration(token_address, pair_address)
            cv = conc.value or {}
            prov = {
                "algo_version": cv.get("algo_version"),
                "raw_top10_pct": cv.get("raw_top10_pct"),
                "adjusted_top10_pct": cv.get("adjusted_top10_pct"),
                "excluded_supply_pct": cv.get("excluded_supply_pct"),
                "excluded_accounts": cv.get("excluded_accounts"),
                "denominator": cv.get("denominator"),
                "owner_count": cv.get("owner_count"),
                "eligible_owner_count": cv.get("eligible_owner_count"),
                "total_held": cv.get("total_held"),
                "eligible_held": cv.get("eligible_held"),
                "pages_fetched": cv.get("pages_fetched"),
                "is_complete": cv.get("is_complete"),
                "pair_address_used": pair_address,
            }
            _existing_top10 = snapshot.fields.get('top10_holders_pct')
            if (conc.status == FieldStatus.OK and cv.get("adjusted_top10_pct") is not None):
                snapshot.fields['top10_holders_pct'] = SecurityField(
                    value=cv["adjusted_top10_pct"], status=FieldStatus.OK,
                    source="helius", observed_at=now, metadata=prov,
                )
            elif _existing_top10 is None:
                snapshot.fields['top10_holders_pct'] = SecurityField(
                    value=None, status=conc.status, source="helius",
                    observed_at=now, error_code=conc.error_code, metadata=prov,
                )

        # ==========================================
        # ۲. سایر شبکه‌ها (EVM): فقط GoPlus
        # ==========================================
        else:
            goplus_data = await self.goplus.check_security(chain, token_address)

            snapshot.fields['holder_count'] = SecurityField(
                value=goplus_data.get('holder_count'),
                status=FieldStatus.OK if goplus_data.get('holder_count') is not None else FieldStatus.UNKNOWN,
                source="goplus",
                observed_at=now,
            )
            snapshot.fields['is_honeypot'] = SecurityField(
                value=goplus_data.get('is_honeypot'),
                status=FieldStatus.OK if goplus_data.get('is_honeypot') is not None else FieldStatus.UNKNOWN,
                source="goplus",
                observed_at=now,
            )
            snapshot.fields['buy_tax'] = SecurityField(
                value=goplus_data.get('buy_tax'),
                status=FieldStatus.OK if goplus_data.get('buy_tax') is not None else FieldStatus.UNKNOWN,
                source="goplus",
                observed_at=now,
            )
            snapshot.fields['sell_tax'] = SecurityField(
                value=goplus_data.get('sell_tax'),
                status=FieldStatus.OK if goplus_data.get('sell_tax') is not None else FieldStatus.UNKNOWN,
                source="goplus",
                observed_at=now,
            )
            snapshot.fields['top10_holders_pct'] = SecurityField(
                value=goplus_data.get('top10_holders_pct'),
                status=FieldStatus.OK if goplus_data.get('top10_holders_pct') is not None else FieldStatus.UNKNOWN,
                source="goplus",
                observed_at=now,
            )

        return snapshot