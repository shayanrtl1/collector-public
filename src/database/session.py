# src/database/session.py
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
from sqlalchemy.orm import sessionmaker
from sqlalchemy.exc import OperationalError, TimeoutError
from config import settings
from src.database.models import Base
import logging
import asyncio
from functools import wraps

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Create async engine with connection pooling and health checks
engine = create_async_engine(
    settings.DATABASE_URL,
    echo=False,  # Set to True for SQL debugging
    future=True,
    # ✅ Connection pool settings for Supabase/PgBouncer compatibility
    pool_pre_ping=True,  # ✅ Ping connection before use (detects closed connections)
    pool_recycle=1800,   # ✅ Recycle connections every 30 minutes
    pool_size=5,         # ✅ Number of connections to maintain
    max_overflow=10,     # ✅ Additional connections when pool is full
    pool_timeout=30,     # ✅ Timeout for getting connection from pool
)

# Create async session factory
async_session = sessionmaker(
    engine,
    class_=AsyncSession,
    expire_on_commit=False
)


async def init_db():
    """Initialize database and create tables"""
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        logger.info("✅ Database initialized successfully")
    except Exception as e:
        logger.error(f"❌ Database initialization failed: {e}")
        raise


async def get_session() -> AsyncSession:
    """Get async database session"""
    async with async_session() as session:
        yield session


async def close_db():
    """Close database connection"""
    await engine.dispose()
    logger.info("Database connection closed")


def retry_on_disconnect(max_retries: int = 3, delay: float = 1.0):
    """
    Decorator that retries database operations on transient errors.
    
    Catches:
    - OperationalError (connection closed, network issues)
    - TimeoutError (pool timeout, query timeout)
    
    Does NOT retry:
    - IntegrityError (duplicate keys, constraint violations)
    - ProgrammingError (SQL syntax errors)
    """
    def decorator(func):
        @wraps(func)
        async def wrapper(*args, **kwargs):
            last_exception = None
            for attempt in range(max_retries):
                try:
                    return await func(*args, **kwargs)
                except (OperationalError, TimeoutError) as e:
                    last_exception = e
                    if attempt < max_retries - 1:
                        wait_time = delay * (2 ** attempt)  # Exponential backoff
                        logger.warning(
                            f"⚠️ Database error (attempt {attempt + 1}/{max_retries}): {e}. "
                            f"Retrying in {wait_time:.1f}s..."
                        )
                        await asyncio.sleep(wait_time)
                    else:
                        logger.error(
                            f"❌ Database error after {max_retries} attempts: {e}"
                        )
            raise last_exception
        return wrapper
    return decorator


# ✅ Convenience function for executing with retry
@retry_on_disconnect(max_retries=3, delay=1.0)
async def execute_with_retry(session: AsyncSession, statement):
    """
    Execute a SQL statement with automatic retry on transient errors.
    
    Usage:
        result = await execute_with_retry(session, select(Signal))
        signals = result.scalars().all()
    """
    return await session.execute(statement)