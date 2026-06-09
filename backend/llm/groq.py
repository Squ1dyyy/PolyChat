import json
import logging
from typing import AsyncIterator, List, Optional

import httpx

from enums.llm_enum import UrlsEnum, UrlsModelEnum
from llm.base import BaseLLMClient

logger = logging.getLogger(__name__)


class GROQClient(BaseLLMClient):
    def __init__(self, api_key: str, http_client: httpx.AsyncClient):
        self.api_key = api_key
        self.url = UrlsEnum.GROQ.value
        self.model_url = UrlsModelEnum.GROQ.value
        self._http = http_client

    async def stream_chat(
        self,
        question: str,
        model: str = "llama-3.3-70b-versatile",
        history: Optional[List[dict]] = None,
        system_prompt: Optional[str] = None,
    ) -> AsyncIterator[str]:

        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        for msg in history or []:
            messages.append({"role": msg["role"], "content": msg["text"]})
        messages.append({"role": "user", "content": question})

        payload = {
            "model": model,
            "messages": messages,
            "stream": True,
        }
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self.api_key}",
        }

        try:
            async with self._http.stream(
                "POST", self.url, json=payload, headers=headers, timeout=60
            ) as response:
                if response.status_code != 200:
                    body = (await response.aread()).decode("utf-8", errors="replace")
                    yield f"[LLM error {response.status_code}] {body}"
                    return

                async for line in response.aiter_lines():
                    if not line or line == "data: [DONE]":
                        continue
                    if not line.startswith("data: "):
                        continue
                    try:
                        chunk = json.loads(line[6:])
                        delta = chunk["choices"][0]["delta"]
                        if content := delta.get("content"):
                            yield content
                    except (json.JSONDecodeError, KeyError, IndexError) as e:
                        logger.warning("Skipping malformed chunk: %s | %s", line, e)
                        continue

        except Exception as e:
            logger.exception("Groq stream failed")
            yield f"\n[LLM exception] {e}"

    async def generate_title(
        self,
        snippets: List[dict],
        model: str = "llama-3.1-8b-instant",
        max_chars: int = 50,
    ) -> Optional[str]:
        """Generate a short chat title from the first messages."""
        system = (
            "You generate concise chat titles. Output ONLY the title — no quotes, "
            "no punctuation at the end, no prefixes like 'Title:'. Use the same "
            "language as the conversation. Maximum 7 words."
        )
        convo = "\n".join(
            f"{m['role'].upper()}: {m['text']}" for m in snippets if m.get("text")
        )
        payload = {
            "model": model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": f"Conversation:\n{convo}\n\nTitle:"},
            ],
            "stream": False,
            "temperature": 0.3,
            "max_tokens": 32,
        }
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self.api_key}",
        }
        try:
            response = await self._http.post(
                self.url, json=payload, headers=headers, timeout=30
            )
            if response.status_code != 200:
                logger.warning(
                    "Groq title-gen failed %s: %s",
                    response.status_code,
                    response.text[:200],
                )
                return None
            data = response.json()
            raw = data["choices"][0]["message"]["content"].strip()
        except Exception:
            logger.exception("Groq title-gen exception")
            return None

        cleaned = raw.strip().strip('"\'`').rstrip(".").strip()
        if not cleaned:
            return None
        if len(cleaned) > max_chars:
            cut = cleaned[:max_chars].rsplit(" ", 1)[0]
            cleaned = cut + "…" if cut else cleaned[:max_chars]
        return cleaned

    # Groq's /models mixes chat LLMs with speech-to-text (whisper), TTS
    # (orpheus, playai-tts) and classifiers (prompt-guard); the API exposes no
    # task/modality field, so non-chat models are excluded by id pattern.
    _NON_CHAT_PATTERNS = ("whisper", "tts", "orpheus", "prompt-guard")

    @classmethod
    def _is_chat_model(cls, model_id: str) -> bool:
        lowered = model_id.lower()
        return not any(p in lowered for p in cls._NON_CHAT_PATTERNS)

    async def get_models(self) -> List[str]:
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self.api_key}",
        }
        try:
            response = await self._http.get(self.model_url, headers=headers)
            response.raise_for_status()
            data = response.json()
            return [
                model["id"]
                for model in data.get("data", [])
                if model.get("active", True) and self._is_chat_model(model["id"])
            ]
        except Exception as e:
            logger.exception("Failed to fetch Groq models")
            return []


async def get_models():
    import os
    from httpx import AsyncClient
    from dotenv import load_dotenv

    load_dotenv()
    api_key = os.getenv("GROQ_API_KEY")

    async with AsyncClient() as http_client:
        client = GROQClient(api_key, http_client)
        models = await client.get_models()
        print("Available models:", models)

if __name__ == "__main__":
    import asyncio
    asyncio.run(get_models())
