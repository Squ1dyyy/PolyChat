from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1 import api_router
from config import config
from core.embedding import EmbeddingService


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.embedding_service = EmbeddingService()

    limits = httpx.Limits(max_connections=100, max_keepalive_connections=50)
    app.state.http_client = httpx.AsyncClient(
        timeout=httpx.Timeout(None, connect=10.0),
        limits=limits,
    )

    try:
        yield
    finally:
        await app.state.http_client.aclose()


app = FastAPI(lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=config.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api_router)


@app.get("/")
def read_root():
    return {"message": "Hello, world!"}
