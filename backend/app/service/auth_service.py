import uuid

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.repository import user_repository
from core import security
from exceptions import AlreadyExists, InvalidCredentials, NotFound
from models.items import User


async def register_user(session: AsyncSession, login: str, password: str) -> User:
    existing = await user_repository.get_by_login(session, login)
    if existing is not None:
        raise AlreadyExists(f"login '{login}' is already taken")

    user = User(login=login, password_hash=security.hash_password(password))
    try:
        await user_repository.add(session, user)
    except IntegrityError as e:
        raise AlreadyExists(f"login '{login}' is already taken") from e
    return user


async def authenticate(session: AsyncSession, login: str, password: str) -> User:
    user = await user_repository.get_by_login(session, login)
    if user is None or not security.verify_password(password, user.password_hash):
        raise InvalidCredentials("invalid login or password")
    return user


async def get_user(session: AsyncSession, user_id: uuid.UUID) -> User:
    user = await user_repository.get_by_id(session, user_id)
    if user is None:
        raise NotFound(f"user {user_id} not found")
    return user
