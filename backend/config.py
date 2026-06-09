import os
from typing import List, Optional

from pydantic_settings import BaseSettings, SettingsConfigDict


class Config(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    HF_HOME: Optional[str] = None

    DATABASE_URL: str

    JWT_SECRET_KEY: str
    JWT_ACCESS_TOKEN_EXPIRES: int = 60 * 60 * 24 * 7

    GEMINI_API_KEY: Optional[str] = None
    GROQ_API_KEY: Optional[str] = None

    EMBEDDING_MODEL_NAME: str = "intfloat/multilingual-e5-large"
    EMBEDDING_DIM: int = 1024

    CORS_ORIGINS: List[str] = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:3000",
    ]

    @property
    def SQLALCHEMY_DATABASE_URL(self) -> str:
        return self.DATABASE_URL


config = Config()

if config.HF_HOME:
    os.environ.setdefault("HF_HOME", config.HF_HOME)
    os.environ.setdefault("HF_HUB_CACHE", os.path.join(config.HF_HOME, "hub"))
