# src/re_evaluation/queue_manager.py
import logging
from datetime import datetime, timedelta, timezone
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession
from src.database.models import ReEvaluationQueue

logger = logging.getLogger(__name__)


class ReEvaluationQueueManager:
    """
    مدیریت صف ارزیابی مجدد: enqueue کردن توکن‌های واجد شرایط
    """

    def __init__(self, session: AsyncSession):
        self.session = session

    async def enqueue_if_eligible(
        self,
        decision_id,
        reject_reasons: list[str],
        decision_at: datetime,
    ) -> bool:
        """
        فقط اگر PAIR_TOO_NEW تنها دلیل رد باشد، به صف اضافه می‌کند.
        """
        # نرمال‌سازی دلایل رد (حذف پارامترهای داخل پرانتز)
        import re
        codes = []
        for r in (reject_reasons or []):
            code = re.sub(r"_\(.*$", "", str(r)).strip()
            if code and code not in codes:
                codes.append(code)

        # فقط اگر PAIR_TOO_NEW تنها دلیل رد باشد
        if codes != ["PAIR_TOO_NEW"]:
            return False

        # زمان چک مجدد: T+10 و T+30 از زمان تصمیم
        if decision_at.tzinfo is None:
            decision_at = decision_at.replace(tzinfo=timezone.utc)

        now = datetime.now(timezone.utc)
        queued_count = 0

        for stage, delay_minutes in [("T10", 10), ("T30", 30)]:
            next_check = decision_at + timedelta(minutes=delay_minutes)
            
            # اگر زمان چک گذشته، فعلاً skip کن (برای داده‌های قدیمی)
            if next_check <= now:
                continue

            stmt = (
                pg_insert(ReEvaluationQueue)
                .values(
                    parent_decision_id=decision_id,
                    evaluation_stage=stage,
                    next_check_at=next_check,
                    status='PENDING',
                    attempt_number=0,
                    max_attempts=3,
                )
                .on_conflict_do_nothing(
                    constraint='uq_requeue_parent_stage'
                )
            )
            await self.session.execute(stmt)
            queued_count += 1

        if queued_count > 0:
            logger.info(
                f"📥 Enqueued {queued_count} re-evaluation tasks for decision {decision_id}"
            )
        return queued_count > 0