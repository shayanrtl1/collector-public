# recalc_outcomes_v06.py — ONE-OFF explicit recalculation to v0.6
import asyncio
import logging
from src.database.session import async_session, init_db
from src.tracker.outcome_calculator import OutcomeCalculator

logging.basicConfig(level=logging.INFO, format="%(levelname)s:%(name)s:%(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)


async def main():
    await init_db()
    async with async_session() as session:
        calc = OutcomeCalculator(session)
        await calc.calculate_outcomes(recalculate_all=True)


if __name__ == "__main__":
    asyncio.run(main())