import uuid
from datetime import datetime
from typing import Optional, Sequence

from sqlalchemy.ext.asyncio import AsyncSession

from app.repository import chat_repository
from exceptions import Forbidden, NotFound
from models.items import Chat, Message, User


async def create_chat(
    session: AsyncSession,
    user: User,
    title: str,
    title_embedding: Optional[list[float]] = None,
    ai_assistant_id: Optional[uuid.UUID] = None,
) -> Chat:
    if ai_assistant_id is not None:
        assistant = await chat_repository.get_assistant(session, ai_assistant_id)
        if assistant is None:
            raise NotFound(f"ai_assistant {ai_assistant_id} not found")

    chat = Chat(
        title=title,
        title_embedding=title_embedding,
        ai_assistant_id=ai_assistant_id,
    )
    chat.users.append(user)
    await chat_repository.add_chat(session, chat)
    return chat


async def find_empty_untitled_chat(
    session: AsyncSession, user_id: uuid.UUID
) -> Optional[Chat]:
    return await chat_repository.find_empty_untitled_chat(session, user_id)


async def list_user_chats(session: AsyncSession, user_id: uuid.UUID) -> Sequence[Chat]:
    return await chat_repository.list_user_chats(session, user_id)


async def search_user_chats_by_embedding(
    session: AsyncSession,
    user_id: uuid.UUID,
    query_embedding: list[float],
    limit: int = 10,
) -> list[tuple[Chat, float, Message]]:
    return await chat_repository.search_user_chats_by_embedding(
        session, user_id, query_embedding, limit=limit
    )


async def get_user_chat(
    session: AsyncSession, chat_id: uuid.UUID, user_id: uuid.UUID
) -> Chat:
    chat = await chat_repository.get_chat_with_users(session, chat_id)
    if chat is None:
        raise NotFound(f"chat {chat_id} not found")
    if not any(u.id == user_id for u in chat.users):
        raise Forbidden("user is not a participant of this chat")
    return chat


async def rename_chat(
    session: AsyncSession,
    chat: Chat,
    new_title: str,
    new_title_embedding: Optional[list[float]] = None,
) -> Chat:
    return await chat_repository.update_chat_title(
        session, chat, new_title=new_title, new_title_embedding=new_title_embedding
    )


async def delete_chat(session: AsyncSession, chat: Chat) -> None:
    await chat_repository.delete_chat(session, chat)


async def add_user_message(
    session: AsyncSession,
    chat: Chat,
    sender_id: uuid.UUID,
    text: str,
    embedding: Optional[list[float]] = None,
) -> Message:
    msg = Message(
        chat_id=chat.id,
        role="user",
        sender_id=sender_id,
        text=text,
        embedding=embedding,
    )
    return await chat_repository.add_message(session, msg)


async def add_assistant_message(
    session: AsyncSession,
    chat: Chat,
    ai_assistant_id: Optional[uuid.UUID],
    text: str,
    embedding: Optional[list[float]] = None,
) -> Message:
    msg = Message(
        chat_id=chat.id,
        role="assistant",
        ai_assistant_id=ai_assistant_id,
        text=text,
        embedding=embedding,
    )
    return await chat_repository.add_message(session, msg)


async def add_system_message(
    session: AsyncSession,
    chat: Chat,
    text: str,
    embedding: Optional[list[float]] = None,
) -> Message:
    msg = Message(
        chat_id=chat.id,
        role="system",
        text=text,
        embedding=embedding,
    )
    return await chat_repository.add_message(session, msg)


async def list_messages(
    session: AsyncSession, chat_id: uuid.UUID
) -> Sequence[Message]:
    return await chat_repository.list_messages(session, chat_id)


async def count_user_messages(session: AsyncSession, chat_id: uuid.UUID) -> int:
    return await chat_repository.count_user_messages(session, chat_id)


async def list_recent_history(
    session: AsyncSession,
    chat_id: uuid.UUID,
    limit: int = 20,
    after: Optional[datetime] = None,
) -> list[tuple[str, str]]:
    return await chat_repository.list_recent_history(
        session, chat_id, limit=limit, after=after
    )


async def get_last_summary(
    session: AsyncSession, chat_id: uuid.UUID
) -> Optional[Message]:
    return await chat_repository.get_last_summary(session, chat_id)
