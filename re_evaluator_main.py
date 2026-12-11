# re_evaluator_main.py
import asyncio
import logging
from src.database.session import async_session, init_db
from src.re_evaluation.worker import ReEvaluationWorker
from src.database.repository import JobRunRepository

logging.basicConfig(level=logging.INFO, format='%(levelname)s:%(name)s:%(message)s')
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)
logger = logging.getLogger(__name__)


async def run_reevaluation_batch():
    print("=== Starting coin_one Re-evaluation Batch (P1-B) ===")

    async with async_session() as session:
        job_repo = JobRunRepository(session)
        run_id = await job_repo.start_job('re_evaluator')
        await session.commit()

        try:
            worker = ReEvaluationWorker(session)
            result = await worker.run_once(max_tasks=10)

            # ✅ اصلاح: منطق PARTIAL/FAILED (مثل tracker_main.py)
            final_status = 'SUCCESS'
            if result['failed'] > 0 and result['success'] > 0:
                final_status = 'PARTIAL'
            elif result['failed'] > 0 and result['success'] == 0:
                final_status = 'FAILED'

            await job_repo.finish_job(
                run_id,
                status=final_status,
                processed_count=result['processed'],
                saved_count=result['success'],
                failed_count=result['failed'],
            )
            await session.commit()

            print(
                f"✅ Processed: {result['processed']}, "
                f"Success: {result['success']}, Failed: {result['failed']}, "
                f"Status: {final_status}"
            )

        except Exception as e:
            logger.error(f"⚠️ Re-evaluation batch failed: {e}")
            await session.rollback()
            await job_repo.finish_job(
                run_id,
                status='FAILED',
                error_summary=str(e)[:500],
            )
            await session.commit()

    print("=== Re-evaluation Batch Completed ===")


async def main():
    await init_db()
    await run_reevaluation_batch()


if __name__ == '__main__':
    asyncio.run(main())