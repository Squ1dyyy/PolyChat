import asyncio
import logging
import uuid
from dataclasses import dataclass
from typing import AsyncIterator, Callable, Dict, List, Optional, Type, Union

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from app.repository import chat_repository
from app.service import chat_service
from config import config
from core.embedding import EmbeddingService
from database.context import session_scope
from enums.llm_enum import LLMProvider
from exceptions import ServiceError
from llm.base import BaseLLMClient
from llm.gemini import GeminiClient
from llm.groq import GROQClient
from models.items import AIAssistant, Chat, SettingsUser, User

logger = logging.getLogger(__name__)


class LLMNotConfigured(ServiceError):
    pass


@dataclass(frozen=True)
class StreamContext:
    chat_id: uuid.UUID
    user_text: str
    history: List[dict]
    system_prompt: Optional[str]
    assistant_id: Optional[uuid.UUID]
    client: BaseLLMClient
    model: Optional[str]


LLM_REGISTRY: Dict[LLMProvider, Type[BaseLLMClient]] = {
    LLMProvider.GEMINI: GeminiClient,
    LLMProvider.GROQ: GROQClient,
}

API_KEY_GETTERS: Dict[LLMProvider, Callable] = {
    LLMProvider.GEMINI: lambda s: (s.gemini_api_key if s else None) or config.GEMINI_API_KEY,
    LLMProvider.GROQ: lambda s: (s.groq_api_key if s else None) or config.GROQ_API_KEY,
}


def _coerce_provider(value: Union[LLMProvider, str, None]) -> Optional[LLMProvider]:
    if value is None or isinstance(value, LLMProvider):
        return value
    try:
        return LLMProvider(value)
    except ValueError:
        raise LLMNotConfigured(f"Unknown LLM provider: {value}")


_MODELS_CACHE_TTL_SECONDS = 600
_models_cache: Dict[LLMProvider, tuple[float, List[str]]] = {}
_models_cache_locks: Dict[LLMProvider, asyncio.Lock] = {}


def invalidate_models_cache() -> None:
    """Drop the cached model lists, e.g. after a user saves new API keys."""
    _models_cache.clear()


async def get_models_for_provider(
    provider: LLMProvider,
    settings: Optional[SettingsUser],
    http_client: httpx.AsyncClient,
) -> List[str]:
    """Fetch the model list for `provider` via its client, cached for TTL seconds.

    Returns an empty list if the API key is not configured or the upstream
    request fails — the endpoint stays usable even if one provider is down.
    """
    if provider not in LLM_REGISTRY:
        return []

    loop = asyncio.get_running_loop()
    now = loop.time()
    cached = _models_cache.get(provider)
    if cached and now - cached[0] < _MODELS_CACHE_TTL_SECONDS:
        return cached[1]

    lock = _models_cache_locks.setdefault(provider, asyncio.Lock())
    async with lock:
        cached = _models_cache.get(provider)
        if cached and loop.time() - cached[0] < _MODELS_CACHE_TTL_SECONDS:
            return cached[1]

        api_key = API_KEY_GETTERS[provider](settings)
        if not api_key:
            _models_cache[provider] = (loop.time(), [])
            return []

        client = LLM_REGISTRY[provider](api_key=api_key, http_client=http_client)
        try:
            models = await client.get_models()
        except Exception:
            logger.exception("Failed to fetch models for %s", provider.value)
            models = []

        _models_cache[provider] = (loop.time(), models)
        return models


async def get_llm_client_for_user(
    session: AsyncSession,
    user: User,
    assistant: Optional[AIAssistant],
    http_client: httpx.AsyncClient,
    provider: Union[LLMProvider, str, None] = None,
) -> BaseLLMClient:
    settings: Optional[SettingsUser] = await chat_repository.get_user_settings(
        session, user.id
    )

    requested = _coerce_provider(provider)
    saved = _coerce_provider(settings.llm_provider if settings else None)

    resolved_provider: LLMProvider = requested or saved or LLMProvider.GROQ

    if resolved_provider not in LLM_REGISTRY:
        raise LLMNotConfigured(f"Unknown LLM provider: {resolved_provider}")

    api_key = API_KEY_GETTERS[resolved_provider](settings)
    if not api_key:
        raise LLMNotConfigured(f"{resolved_provider.value} API key is not configured")

    return LLM_REGISTRY[resolved_provider](api_key=api_key, http_client=http_client)


def _rows_to_history(rows: list[tuple[str, str]]) -> List[dict]:
    return [
        {"role": role, "text": text}
        for role, text in rows
        if role in ("user", "assistant")
    ]


SUMMARY_PREFIX = "Summary of the earlier conversation:\n"


async def _build_history(
    session: AsyncSession, chat_id: uuid.UUID, history_limit: int
) -> List[dict]:
    """History for the LLM: last summary (if any) + messages created after it."""
    summary = await chat_service.get_last_summary(session, chat_id)
    recent = await chat_service.list_recent_history(
        session,
        chat_id,
        limit=history_limit,
        after=summary.created_at if summary else None,
    )
    history = _rows_to_history(recent[:-1] if recent and recent[-1][0] == "user" else recent)
    if summary:
        history.insert(0, {"role": "user", "text": SUMMARY_PREFIX + summary.text})
    return history


async def prepare_stream_context(
    session: AsyncSession,
    chat: Chat,
    user: User,
    user_text: str,
    embedder: EmbeddingService,
    http_client: httpx.AsyncClient,
    provider: Union[LLMProvider, str, None] = None,
    model: Optional[str] = None,
    history_limit: int = 20,
) -> StreamContext:
    assistant: Optional[AIAssistant] = None
    if chat.ai_assistant_id is not None:
        assistant = await chat_repository.get_assistant(session, chat.ai_assistant_id)

    history = await _build_history(session, chat.id, history_limit)

    client = await get_llm_client_for_user(session, user, assistant, http_client, provider=provider)

    system_prompt = assistant.system_prompt if assistant else None
    assistant_id = assistant.id if assistant else None

    await session.commit()

    return StreamContext(
        chat_id=chat.id,
        user_text=user_text,
        history=history,
        system_prompt=system_prompt,
        assistant_id=assistant_id,
        client=client,
        model=model,
    )


async def stream_only(ctx: StreamContext) -> AsyncIterator[str]:
    kwargs: dict = {
        "question": ctx.user_text,
        "history": ctx.history,
        "system_prompt": ctx.system_prompt,
    }
    if ctx.model:
        kwargs["model"] = ctx.model
    async for chunk in ctx.client.stream_chat(**kwargs):
        yield chunk


SUMMARY_SYSTEM_PROMPT = (
    "You compress chat history. Write a concise summary of the conversation "
    "that preserves: user goals, key facts, decisions, names, numbers and "
    "unresolved questions. Use the same language as the conversation. "
    "Output ONLY the summary text."
)


@dataclass(frozen=True)
class CompactContext:
    chat_id: uuid.UUID
    question: str
    client: BaseLLMClient
    model: Optional[str]


async def prepare_compact_context(
    session: AsyncSession,
    chat: Chat,
    user: User,
    http_client: httpx.AsyncClient,
    provider: Union[LLMProvider, str, None] = None,
    model: Optional[str] = None,
    limit: int = 100,
) -> CompactContext:
    """Build everything needed to stream a history summary.

    Provider/model resolve exactly like the stream endpoint: explicit query
    params, then the user's saved settings, then the default provider.
    """
    prev_summary = await chat_service.get_last_summary(session, chat.id)
    rows = await chat_service.list_recent_history(
        session,
        chat.id,
        limit=limit,
        after=prev_summary.created_at if prev_summary else None,
    )
    snippets = [{"role": role, "text": text} for role, text in rows]
    if not any(s["role"] in ("user", "assistant") for s in snippets):
        raise ServiceError("nothing to compact: no new messages since last summary")
    if prev_summary:
        snippets.insert(0, {"role": "system", "text": prev_summary.text})

    client = await get_llm_client_for_user(
        session, user, None, http_client, provider=provider
    )

    convo = "\n".join(
        f"{s['role'].upper()}: {s['text']}" for s in snippets if s.get("text")
    )
    return CompactContext(
        chat_id=chat.id,
        question=f"Conversation:\n{convo}\n\nSummary:",
        client=client,
        model=model,
    )


async def stream_compact(ctx: CompactContext) -> AsyncIterator[str]:
    kwargs: dict = {
        "question": ctx.question,
        "system_prompt": SUMMARY_SYSTEM_PROMPT,
    }
    if ctx.model:
        kwargs["model"] = ctx.model
    async for chunk in ctx.client.stream_chat(**kwargs):
        yield chunk


async def persist_summary_bg(
    chat_id: uuid.UUID,
    full_text: str,
    embedder: EmbeddingService,
) -> None:
    """Save a finished summary as a system message — the new context boundary."""
    if not full_text or full_text.startswith("[LLM error") or "[LLM exception]" in full_text:
        logger.warning("summary for chat %s not saved: empty or error output", chat_id)
        return
    try:
        embedding = (await embedder.get_embeddings(full_text)).tolist()
        async with session_scope() as session:
            chat = await chat_repository.get_chat(session, chat_id)
            if chat is None:
                logger.warning("chat %s disappeared before summary save", chat_id)
                return
            await chat_service.add_system_message(
                session, chat, text=full_text, embedding=embedding
            )
            await session.commit()
            logger.info("saved compact summary for chat %s", chat_id)
    except Exception:
        logger.exception("Failed to persist summary for chat %s", chat_id)


def schedule_summary_save(
    chat_id: uuid.UUID,
    full_text: str,
    embedder: EmbeddingService,
) -> asyncio.Task:
    return asyncio.create_task(persist_summary_bg(chat_id, full_text, embedder))


async def persist_assistant_message_bg(
    chat_id: uuid.UUID,
    assistant_id: Optional[uuid.UUID],
    full_text: str,
    embedder: EmbeddingService,
) -> None:
    if not full_text:
        return
    try:
        ai_embedding = (await embedder.get_embeddings(full_text)).tolist()
        async with session_scope() as session:
            chat = await chat_repository.get_chat(session, chat_id)
            if chat is None:
                logger.warning("chat %s disappeared before assistant save", chat_id)
                return
            await chat_service.add_assistant_message(
                session,
                chat,
                ai_assistant_id=assistant_id,
                text=full_text,
                embedding=ai_embedding,
            )
            await session.commit()
    except Exception:
        logger.exception("Failed to persist assistant message for chat %s", chat_id)


def schedule_assistant_save(
    chat_id: uuid.UUID,
    assistant_id: Optional[uuid.UUID],
    full_text: str,
    embedder: EmbeddingService,
) -> asyncio.Task:
    return asyncio.create_task(
        persist_assistant_message_bg(chat_id, assistant_id, full_text, embedder)
    )


TITLE_AUTOGEN_TRIGGER_COUNT = 3
TITLE_AUTOGEN_PLACEHOLDER = "untitled"


async def maybe_autogenerate_title_bg(
    chat_id: uuid.UUID,
    embedder: EmbeddingService,
    http_client: httpx.AsyncClient,
) -> None:
    """Generate a meaningful chat title via Groq once enough user messages exist."""
    try:
        logger.info("title autogen check for chat %s", chat_id)
        api_key = config.GROQ_API_KEY
        if not api_key:
            logger.warning("title autogen skipped: GROQ_API_KEY not set")
            return

        async with session_scope() as session:
            chat = await chat_repository.get_chat(session, chat_id)
            if chat is None:
                logger.info("title autogen skipped: chat %s gone", chat_id)
                return
            if chat.title != TITLE_AUTOGEN_PLACEHOLDER:
                logger.info(
                    "title autogen skipped: chat %s already named %r",
                    chat_id, chat.title,
                )
                return

            user_count = await chat_service.count_user_messages(session, chat_id)
            if user_count < TITLE_AUTOGEN_TRIGGER_COUNT:
                logger.debug(
                    "title autogen skipped: only %d user messages (need %d)",
                    user_count, TITLE_AUTOGEN_TRIGGER_COUNT,
                )
                return

            recent = await chat_service.list_recent_history(session, chat_id, limit=6)
            snippets = [{"role": role, "text": text} for role, text in recent]

        groq = GROQClient(api_key=api_key, http_client=http_client)
        title = await groq.generate_title(snippets)
        if not title:
            return

        title_embedding = (await embedder.get_embeddings(title)).tolist()

        async with session_scope() as session:
            chat = await chat_repository.get_chat(session, chat_id)
            if chat is None:
                return
            if chat.title != TITLE_AUTOGEN_PLACEHOLDER:
                return
            await chat_service.rename_chat(
                session, chat, new_title=title, new_title_embedding=title_embedding
            )
            await session.commit()
            logger.info("autogenerated title for chat %s: %r", chat_id, title)
    except Exception:
        logger.exception("title autogen failed for chat %s", chat_id)


def schedule_title_autogen(
    chat_id: uuid.UUID,
    embedder: EmbeddingService,
    http_client: httpx.AsyncClient,
) -> asyncio.Task:
    return asyncio.create_task(
        maybe_autogenerate_title_bg(chat_id, embedder, http_client)
    )
