"""Common router dependencies: DB session, current user, embedder, http client."""
from typing import Annotated, Optional

import httpx
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError
from sqlalchemy.ext.asyncio import AsyncSession

from app.service import auth_service
from core import security
from core.embedding import EmbeddingService
from database.context import get_db
from exceptions import NotFound
from models.items import User

bearer_scheme = HTTPBearer(auto_error=False, description="Paste JWT access token")


def _extract_token(creds: Optional[HTTPAuthorizationCredentials]) -> str:
    if creds is None or not creds.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="missing bearer token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return creds.credentials


SessionDep = Annotated[AsyncSession, Depends(get_db)]


def get_embedding_service(request: Request) -> EmbeddingService:
    return request.app.state.embedding_service


EmbeddingDep = Annotated[EmbeddingService, Depends(get_embedding_service)]


def get_http_client(request: Request) -> httpx.AsyncClient:
    return request.app.state.http_client


HttpClientDep = Annotated[httpx.AsyncClient, Depends(get_http_client)]


async def get_current_user(
    session: SessionDep,
    creds: Annotated[Optional[HTTPAuthorizationCredentials], Depends(bearer_scheme)],
) -> User:
    credentials_exc = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="invalid or expired token",
        headers={"WWW-Authenticate": "Bearer"},
    )
    token = _extract_token(creds)
    try:
        user_id = security.decode_access_token(token)
    except JWTError:
        raise credentials_exc

    try:
        return await auth_service.get_user(session, user_id)
    except NotFound:
        raise credentials_exc


CurrentUser = Annotated[User, Depends(get_current_user)]


async def get_bearer_token(
    creds: Annotated[Optional[HTTPAuthorizationCredentials], Depends(bearer_scheme)],
) -> str:
    return _extract_token(creds)


TokenDep = Annotated[str, Depends(get_bearer_token)]
