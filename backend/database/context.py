from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession
from typing_extensions import AsyncGenerator

from config import config

DATABASE_URL = config.DATABASE_URL

engine = create_async_engine(
	DATABASE_URL,
	echo=False,
	pool_size=20,
	max_overflow=40,
	pool_pre_ping=True,
	pool_recycle=3600,
)
AsyncSessionLocal = async_sessionmaker(bind=engine, expire_on_commit=False)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
	async with AsyncSessionLocal() as session:
		yield session


def session_scope():
	"""Async context manager for short-lived sessions outside FastAPI dependencies."""
	return AsyncSessionLocal()
