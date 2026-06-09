import uuid
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models.items import User


async def get_by_id(session: AsyncSession, user_id: uuid.UUID) -> Optional[User]:
    return await session.get(User, user_id)


async def get_by_login(session: AsyncSession, login: str) -> Optional[User]:
    stmt = select(User).where(User.login == login)
    return (await session.execute(stmt)).scalar_one_or_none()


async def add(session: AsyncSession, user: User) -> None:
    session.add(user)
    await session.flush()
