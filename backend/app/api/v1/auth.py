from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm

from app.api.v1.dependencies import SessionDep
from app.schemas import TokenResponse, UserLogin, UserPublic, UserRegister
from app.service import auth_service
from core import security
from exceptions import AlreadyExists, InvalidCredentials

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
async def register(payload: UserRegister, session: SessionDep) -> TokenResponse:
    try:
        user = await auth_service.register_user(session, payload.login, payload.password)
    except AlreadyExists as e:
        raise HTTPException(status.HTTP_409_CONFLICT, detail=str(e))

    await session.commit()
    token = security.create_access_token(user.id)
    return TokenResponse(access_token=token, user=UserPublic.model_validate(user))


@router.post("/login", response_model=TokenResponse)
async def login(payload: UserLogin, session: SessionDep) -> TokenResponse:
    try:
        user = await auth_service.authenticate(session, payload.login, payload.password)
    except InvalidCredentials as e:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail=str(e))

    token = security.create_access_token(user.id)
    return TokenResponse(access_token=token, user=UserPublic.model_validate(user))


@router.post("/token", response_model=TokenResponse)
async def token(
    form: Annotated[OAuth2PasswordRequestForm, Depends()],
    session: SessionDep,
) -> TokenResponse:
    try:
        user = await auth_service.authenticate(session, form.username, form.password)
    except InvalidCredentials as e:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail=str(e))

    access_token = security.create_access_token(user.id)
    return TokenResponse(access_token=access_token, user=UserPublic.model_validate(user))
