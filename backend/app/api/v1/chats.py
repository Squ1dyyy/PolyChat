import asyncio
import json
import uuid
from typing import List, Optional

from fastapi import APIRouter, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from jose import JWTError
from sqlalchemy import text

from app.api.v1.dependencies import (
    CurrentUser,
    EmbeddingDep,
    HttpClientDep,
    SessionDep,
    TokenDep,
)
from app.repository import chat_repository
from app.schemas import (
    ChatCreate,
    ChatPublic,
    ChatSearchHit,
    ChatUpdate,
    ChatWithMessages,
    LLMProviderInfo,
    MessageCreate,
    MessagePublic,
)
from app.service import auth_service, chat_service, llm_service
from app.service.llm_service import LLMNotConfigured
from core import security
from database.context import session_scope
from enums.llm_enum import LLMProvider
from exceptions import Forbidden, NotFound, ServiceError

router = APIRouter(prefix="/chats", tags=["chats"])


def _normalize_title(raw: Optional[str]) -> str:
    if raw is None:
        return "untitled"
    stripped = raw.strip()
    return stripped if stripped else "untitled"


@router.post("", response_model=ChatPublic, status_code=status.HTTP_201_CREATED)
async def create_chat(
        payload: ChatCreate,
        session: SessionDep,
        user: CurrentUser,
        embedder: EmbeddingDep,
) -> ChatPublic:
    title = _normalize_title(payload.title)

    if title == "untitled" and payload.ai_assistant_id is None:
        await session.execute(
            text(
                "SELECT pg_advisory_xact_lock("
                "hashtext('chats:create_untitled'), hashtext(:uid)"
                ")"
            ),
            {"uid": str(user.id)},
        )
        existing = await chat_service.find_empty_untitled_chat(session, user.id)
        if existing is not None:
            await session.commit()
            return ChatPublic.model_validate(existing)

    title_embedding = (await embedder.get_embeddings(title)).tolist()

    try:
        chat = await chat_service.create_chat(
            session,
            user,
            title=title,
            title_embedding=title_embedding,
            ai_assistant_id=payload.ai_assistant_id,
        )
    except NotFound as e:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=str(e))

    await session.commit()
    return ChatPublic.model_validate(chat)


@router.get("", response_model=List[ChatPublic])
async def list_chats(session: SessionDep, user: CurrentUser) -> List[ChatPublic]:
    chats = await chat_service.list_user_chats(session, user.id)
    return [ChatPublic.model_validate(c) for c in chats]


@router.get("/providers", response_model=List[LLMProviderInfo])
async def list_providers(
        session: SessionDep,
        user: CurrentUser,
        http_client: HttpClientDep,
) -> List[LLMProviderInfo]:
    """List LLM providers and their available models (fetched via each client's API)."""
    settings = await chat_repository.get_user_settings(session, user.id)
    providers = list(LLMProvider)
    models_per_provider = await asyncio.gather(
        *(llm_service.get_models_for_provider(p, settings, http_client) for p in providers)
    )
    return [
        LLMProviderInfo(id=p.value, label=p.label, models=models)
        for p, models in zip(providers, models_per_provider)
    ]


@router.get("/search", response_model=List[ChatSearchHit])
async def search_chats(
        session: SessionDep,
        user: CurrentUser,
        embedder: EmbeddingDep,
        q: str = Query(min_length=1, max_length=200, description="Search query"),
        limit: int = Query(10, ge=1, le=50),
) -> List[ChatSearchHit]:
    """Semantic search over messages via pgvector cosine distance."""
    query_text = q.strip()
    if not query_text:
        return []
    query_emb = (await embedder.get_embeddings(query_text, is_query=True)).tolist()
    hits = await chat_service.search_user_chats_by_embedding(
        session, user.id, query_emb, limit=limit
    )
    return [
        ChatSearchHit(
            id=chat.id,
            title=chat.title,
            created_at=chat.created_at,
            ai_assistant_id=chat.ai_assistant_id,
            score=score,
            snippet=_truncate_snippet(best_msg.text),
            snippet_role=best_msg.role,
        )
        for chat, score, best_msg in hits
    ]


def _truncate_snippet(text: str, max_len: int = 160) -> str:
    flat = " ".join(text.split())
    if len(flat) <= max_len:
        return flat
    return flat[: max_len - 1].rstrip() + "…"


@router.patch("/{chat_id}", response_model=ChatPublic)
async def rename_chat(
        chat_id: uuid.UUID,
        payload: ChatUpdate,
        session: SessionDep,
        user: CurrentUser,
        embedder: EmbeddingDep,
) -> ChatPublic:
    chat = await _ensure_access(session, chat_id, user.id)
    new_title = _normalize_title(payload.title)
    if new_title == chat.title:
        return ChatPublic.model_validate(chat)

    title_embedding = (await embedder.get_embeddings(new_title)).tolist()
    updated = await chat_service.rename_chat(
        session, chat, new_title=new_title, new_title_embedding=title_embedding
    )
    await session.commit()
    return ChatPublic.model_validate(updated)


@router.delete("/{chat_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_chat(
        chat_id: uuid.UUID, session: SessionDep, user: CurrentUser
) -> None:
    chat = await _ensure_access(session, chat_id, user.id)
    await chat_service.delete_chat(session, chat)
    await session.commit()


@router.get("/{chat_id}", response_model=ChatWithMessages)
async def get_chat(
        chat_id: uuid.UUID, session: SessionDep, user: CurrentUser
) -> ChatWithMessages:
    chat = await _ensure_access(session, chat_id, user.id)
    messages = await chat_service.list_messages(session, chat.id)
    return ChatWithMessages(
        id=chat.id,
        title=chat.title,
        created_at=chat.created_at,
        ai_assistant_id=chat.ai_assistant_id,
        messages=[MessagePublic.model_validate(m) for m in messages],
    )


@router.post(
    "/{chat_id}/messages",
    response_model=MessagePublic,
    status_code=status.HTTP_201_CREATED,
)
async def post_message(
        chat_id: uuid.UUID,
        payload: MessageCreate,
        session: SessionDep,
        user: CurrentUser,
        embedder: EmbeddingDep,
) -> MessagePublic:
    chat = await _ensure_access(session, chat_id, user.id)
    embedding = (await embedder.get_embeddings(payload.text)).tolist()
    msg = await chat_service.add_user_message(
        session, chat, user.id, payload.text, embedding=embedding
    )
    await session.commit()
    return MessagePublic.model_validate(msg)


@router.post("/{chat_id}/stream")
async def stream_assistant(
        chat_id: uuid.UUID,
        payload: MessageCreate,
        token: TokenDep,
        embedder: EmbeddingDep,
        http_client: HttpClientDep,
        provider: Optional[str] = Query(None),
        model: Optional[str] = Query(None),
):
    """SSE stream of the AI assistant response."""
    try:
        user_id = security.decode_access_token(token)
    except JWTError:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            detail="invalid or expired token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        async with session_scope() as session:
            try:
                user = await auth_service.get_user(session, user_id)
            except NotFound:
                raise HTTPException(
                    status.HTTP_401_UNAUTHORIZED,
                    detail="invalid or expired token",
                    headers={"WWW-Authenticate": "Bearer"},
                )

            chat = await _ensure_access(session, chat_id, user.id)

            ctx = await llm_service.prepare_stream_context(
                session, chat, user, payload.text, embedder, http_client,
                provider=provider, model=model,
            )
    except LLMNotConfigured as e:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(e))

    async def event_stream():
        buffer: list[str] = []
        try:
            async for chunk in llm_service.stream_only(ctx):
                buffer.append(chunk)
                yield f"data: {json.dumps({'delta': chunk}, ensure_ascii=False)}\n\n"
            yield "data: {\"done\": true}\n\n"
        except Exception as e:
            yield f"data: {json.dumps({'error': str(e)}, ensure_ascii=False)}\n\n"
        finally:
            llm_service.schedule_assistant_save(
                chat_id=ctx.chat_id,
                assistant_id=ctx.assistant_id,
                full_text="".join(buffer).strip(),
                embedder=embedder,
            )
            llm_service.schedule_title_autogen(
                chat_id=ctx.chat_id,
                embedder=embedder,
                http_client=http_client,
            )

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/{chat_id}/compact")
async def compact_chat(
        chat_id: uuid.UUID,
        token: TokenDep,
        embedder: EmbeddingDep,
        http_client: HttpClientDep,
        provider: Optional[str] = Query(None),
        model: Optional[str] = Query(None),
        limit: int = Query(100, ge=1, le=200),
):
    """SSE stream of a history summary; saved as a system message when done.

    Provider/model resolve the same way as the stream endpoint.
    """
    try:
        user_id = security.decode_access_token(token)
    except JWTError:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            detail="invalid or expired token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        async with session_scope() as session:
            try:
                user = await auth_service.get_user(session, user_id)
            except NotFound:
                raise HTTPException(
                    status.HTTP_401_UNAUTHORIZED,
                    detail="invalid or expired token",
                    headers={"WWW-Authenticate": "Bearer"},
                )

            chat = await _ensure_access(session, chat_id, user.id)

            ctx = await llm_service.prepare_compact_context(
                session, chat, user, http_client,
                provider=provider, model=model, limit=limit,
            )
    except LLMNotConfigured as e:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(e))
    except ServiceError as e:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail=str(e))

    async def event_stream():
        buffer: list[str] = []
        try:
            async for chunk in llm_service.stream_compact(ctx):
                buffer.append(chunk)
                yield f"data: {json.dumps({'delta': chunk}, ensure_ascii=False)}\n\n"
            yield "data: {\"done\": true}\n\n"
        except Exception as e:
            yield f"data: {json.dumps({'error': str(e)}, ensure_ascii=False)}\n\n"
        finally:
            llm_service.schedule_summary_save(
                chat_id=ctx.chat_id,
                full_text="".join(buffer).strip(),
                embedder=embedder,
            )

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/{chat_id}/messages", response_model=List[MessagePublic])
async def list_chat_messages(
        chat_id: uuid.UUID, session: SessionDep, user: CurrentUser
) -> List[MessagePublic]:
    await _ensure_access(session, chat_id, user.id)
    messages = await chat_service.list_messages(session, chat_id)
    return [MessagePublic.model_validate(m) for m in messages]


async def _ensure_access(session, chat_id: uuid.UUID, user_id: uuid.UUID):
    try:
        return await chat_service.get_user_chat(session, chat_id, user_id)
    except NotFound as e:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=str(e))
    except Forbidden as e:
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail=str(e))
