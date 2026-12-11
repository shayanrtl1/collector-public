import asyncio
import logging
from src.database.session import async_session, init_db
from src.tracker.price_tracker import PriceTracker
from src.tracker.outcome_calculator import OutcomeCalculator
from src.database.repository import JobRunRepository
import sys

# فیکس انکودینگ برای ویندوز
if sys.stdout.encoding != 'utf-8':
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    sys.stderr.reconfigure(encoding='utf-8', errors='replace')

logging.basicConfig(level=logging.INFO, format='%(levelname)s:%(name)s:%(message)s')
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)
logger = logging.getLogger(__name__)

async def run_tracker_phase():
    print("=== Starting coin_one Tracker & Outcome Batch ===")
    
    # ۱. باز کردن Session دیتابیس
    async with async_session() as session:
        job_repo = JobRunRepository(session)
        
        # ۲. ثبت شروع کار در دیتابیس
        run_id = await job_repo.start_job('tracker')
        await session.commit()
        
        try:
            # ۳. اجرای Tracker
            tracker = PriceTracker(session)
            due_tokens = await tracker.get_due_tokens()
            print(f"🔍 Found {len(due_tokens)} tokens due for price tracking.")
            
            # تابع fetch_and_save_prices حالا سه مقدار برمی‌گرداند
            success, fail, no_price = await tracker.fetch_and_save_prices(due_tokens)
            
            # ۴. اجرای Outcome Calculator
            calculator = OutcomeCalculator(session)
            await calculator.calculate_outcomes()
            
            # ۵. تعیین وضعیت نهایی Job
            final_status = 'SUCCESS'
            if fail > 0 and success > 0:
                final_status = 'PARTIAL'
            elif fail > 0 and success == 0:
                final_status = 'FAILED'
            
            # ۶. ثبت پایان کار با جزئیات کامل
            await job_repo.finish_job(
                run_id=run_id, 
                status=final_status, 
                processed_count=len(due_tokens),
                saved_count=success,
                failed_count=fail,
                skipped_count=no_price,
                api_success_count=success,
                api_fail_count=fail,
                no_price_count=no_price
            )
            await session.commit()
            print("=== Tracker Batch Completed ===")
            
        except Exception as e:
            logger.error(f"❌ Tracker failed: {e}")
            await session.rollback()
            await job_repo.finish_job(
                run_id=run_id, 
                status='FAILED', 
                error_summary=str(e)[:500]
            )
            await session.commit()

async def main():
    await init_db()
    await run_tracker_phase()

if __name__ == '__main__':
    asyncio.run(main())