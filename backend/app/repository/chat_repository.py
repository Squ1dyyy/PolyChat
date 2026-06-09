import uuid
from datetime import datetime
from typing import Optional, Sequence

from sqlalchemy import func, literal_column, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from models.items import AIAssistant, Chat, Message, SettingsUser, User


async def get_chat(session: AsyncSession, chat_id: uuid.UUID) -> Optional[Chat]:
    return await session.get(Chat, chat_id)


async def get_chat_with_users(
    session: AsyncSession, chat_id: uuid.UUID
) -> Optional[Chat]:
    stmt = (
        select(Chat)
        .options(selectinload(Chat.users))
        .where(Chat.id == chat_id)
    )
    return (await session.execute(stmt)).scalar_one_or_none()


async def add_chat(session: AsyncSession, chat: Chat) -> None:
    session.add(chat)
    await session.flush()


async def delete_chat(session: AsyncSession, chat: Chat) -> None:
    await session.delete(chat)
    await session.flush()


async def update_chat_title(
    session: AsyncSession,
    chat: Chat,
    new_title: str,
    new_title_embedding: Optional[list[float]] = None,
) -> Chat:
    chat.title = new_title
    if new_title_embedding is not None:
        chat.title_embedding = new_title_embedding
    await session.flush()
    return chat


async def find_empty_untitled_chat(
    session: AsyncSession, user_id: uuid.UUID
) -> Optional[Chat]:
    """Return the most recent empty 'untitled' chat for the user, if any."""
    stmt = (
        select(Chat)
        .join(Chat.users)
        .outerjoin(Message, Message.chat_id == Chat.id)
        .where(User.id == user_id)
        .where(Chat.title == "untitled")
        .group_by(Chat.id)
        .having(func.count(Message.id) == 0)
        .order_by(Chat.created_at.desc())
        .limit(1)
    )
    return (await session.execute(stmt)).scalar_one_or_none()


async def list_user_chats(
    session: AsyncSession, user_id: uuid.UUID
) -> Sequence[Chat]:
    stmt = (
        select(Chat)
        .join(Chat.users)
        .where(User.id == user_id)
        .order_by(Chat.created_at.desc())
    )
    return (await session.execute(stmt)).scalars().all()


async def search_user_chats_by_embedding(
    session: AsyncSession,
    user_id: uuid.UUID,
    query_embedding: list[float],
    limit: int = 10,
) -> list[tuple[Chat, float, Message]]:
    """Semantic chat search by message content (pgvector cosine)."""
    distance = Message.embedding.cosine_distance(query_embedding)

    ranked = (
        select(
            Message.id.label("msg_id"),
            Message.chat_id.label("chat_id"),
            Message.text.label("msg_text"),
            distance.label("distance"),
            func.row_number()
            .over(partition_by=Message.chat_id, order_by=distance.asc())
            .label("rn"),
        )
        .join(Chat, Chat.id == Message.chat_id)
        .join(Chat.users)
        .where(User.id == user_id)
        .where(Message.embedding.is_not(None))
        .subquery()
    )

    stmt = (
        select(
            Chat,
            ranked.c.distance,
            ranked.c.msg_id,
            ranked.c.msg_text,
        )
        .join(ranked, ranked.c.chat_id == Chat.id)
        .where(literal_column("rn") == 1)
        .order_by(ranked.c.distance.asc())
        .limit(limit)
    )

    rows = (await session.execute(stmt)).all()

    msg_ids = [row.msg_id for row in rows]
    messages_by_id: dict[uuid.UUID, Message] = {}
    if msg_ids:
        msg_stmt = select(Message).where(Message.id.in_(msg_ids))
        messages_by_id = {
            m.id: m for m in (await session.execute(msg_stmt)).scalars().all()
        }

    return [
        (chat, 1.0 - float(dist), messages_by_id[msg_id])
        for chat, dist, msg_id, _ in rows
    ]


async def get_assistant(
    session: AsyncSession, assistant_id: uuid.UUID
) -> Optional[AIAssistant]:
    return await session.get(AIAssistant, assistant_id)


async def add_message(session: AsyncSession, msg: Message) -> Message:
    session.add(msg)
    await session.flush()
    return msg


async def list_messages(
    session: AsyncSession, chat_id: uuid.UUID
) -> Sequence[Message]:
    stmt = (
        select(Message)
        .where(Message.chat_id == chat_id)
        .order_by(Message.created_at)
    )
    return (await session.execute(stmt)).scalars().all()


async def count_user_messages(session: AsyncSession, chat_id: uuid.UUID) -> int:
    stmt = (
        select(func.count(Message.id))
        .where(Message.chat_id == chat_id)
        .where(Message.role == "user")
    )
    return int((await session.execute(stmt)).scalar_one())


async def list_recent_history(
    session: AsyncSession,
    chat_id: uuid.UUID,
    limit: int = 20,
    after: Optional[datetime] = None,
) -> list[tuple[str, str]]:
    stmt = (
        select(Message.role, Message.text)
        .where(Message.chat_id == chat_id)
    )
    if after is not None:
        stmt = stmt.where(Message.created_at > after)
    stmt = stmt.order_by(Message.created_at.desc()).limit(limit)
    rows = (await session.execute(stmt)).all()
    return [(role, text) for role, text in reversed(rows)]


async def get_last_summary(
    session: AsyncSession, chat_id: uuid.UUID
) -> Optional[Message]:
    stmt = (
        select(Message)
        .where(Message.chat_id == chat_id)
        .where(Message.role == "system")
        .order_by(Message.created_at.desc())
        .limit(1)
    )
    return (await session.execute(stmt)).scalars().first()


async def get_user_settings(
    session: AsyncSession, user_id: uuid.UUID
) -> Optional[SettingsUser]:
    stmt = select(SettingsUser).where(SettingsUser.user_id == user_id)
    return (await session.execute(stmt)).scalar_one_or_none()


async def add_user_settings(session: AsyncSession, settings: SettingsUser) -> None:
    session.add(settings)
    await session.flush()

