# src/security/helius.py
import logging
import httpx
from datetime import datetime, timezone
from .base import SecurityField, FieldStatus
from .key_pool import HeliusKeyPool

logger = logging.getLogger(__name__)


class HeliusValidationError(Exception):
    """مشکل از داده است نه کلید: مثلاً mint هنوز روی چین قابل خواندن نیست"""


class HeliusKeyError(Exception):
    """مشکل از کلید/سرویس است: rate limit، auth، خطای سرور"""


class HeliusProvider:
    def __init__(self):
        self.key_pool = HeliusKeyPool()
        self.client = httpx.AsyncClient(timeout=15.0)

    async def _fetch_holder_pages(self, base_url: str, token_address: str) -> dict:
        """
        واکشی صفحه‌بندی‌شده حساب‌های توکن و تجمیع مالکان یکتا.
        استثناهای متمایز پرتاب می‌کند تا لایه بالا درست تصمیم بگیرد.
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

            # خطاهای مربوط به کلید/سرویس
            if response.status_code in (401, 403, 429, 500, 502, 503, 504):
                raise HeliusKeyError(f"http_{response.status_code}")

            response.raise_for_status()
            data = response.json()

            if "error" in data:
                msg = str(data["error"].get("message", "unknown"))
                low = msg.lower()
                # خطای داده: mint نامعتبر/هنوز deploy نشده -> تقصیر کلید نیست
                if "invalid pubkey" in low or "validation" in low or "not found" in low:
                    raise HeliusValidationError(msg)
                # بقیه خطاهای RPC -> مشکل سرویس، کلید بعدی را امتحان کن
                raise HeliusKeyError(f"rpc_error: {msg}")

            result = data.get("result") or {}
            accounts = result.get("token_accounts") or []

            # mint معتبر است ولی هیچ حساب با موجودی ندارد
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
                # حساب‌های با موجودی صفر هولدر فعال نیستند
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
                # 🛡️ داده نامعلوم = UNKNOWN، نه صفر. کلید هم مقصر نیست.
                logger.info(f"ℹ️ Helius: mint not readable yet for {token_address[:16]}: {e}")
                return SecurityField(
                    value=None,
                    status=FieldStatus.UNKNOWN,
                    source="helius",
                    observed_at=now,
                    error_code="MINT_NOT_READABLE",
                    metadata={"detail": str(e)[:200]},
                )

            except HeliusKeyError as e:
                logger.warning(f"⚠️ Helius key issue ({api_key[:8]}...): {e}")
                self.key_pool.report_failure(api_key, str(e))
                last_error = str(e)
                continue

            except httpx.HTTPError as e:
                logger.warning(f"⚠️ Helius network error ({api_key[:8]}...): {e}")
                self.key_pool.report_failure(api_key, f"net:{type(e).__name__}")
                last_error = str(e)
                continue

            except Exception as e:
                logger.error(f"❌ Helius unexpected error ({api_key[:8]}...): {e}")
                self.key_pool.report_failure(api_key, str(e))
                last_error = str(e)
                continue

            # ✅ موفقیت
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