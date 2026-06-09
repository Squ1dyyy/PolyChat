import json
import logging
from abc import ABC
from typing import AsyncIterator, List, Optional

import httpx

from enums.llm_enum import UrlsEnum, UrlsModelEnum
from llm.base import BaseLLMClient

logger = logging.getLogger(__name__)


class GeminiClient(BaseLLMClient, ABC):
	def __init__(self, api_key: str, http_client: httpx.AsyncClient):
		self.api_key = api_key
		self.url = UrlsEnum.GEMINI.value
		self.model_url = UrlsModelEnum.GEMINI.value
		self._http = http_client

	async def stream_chat(
			self,
			question: str,
			model: str = "gemini-3.5-flash",
			history: Optional[List[dict]] = None,
			system_prompt: Optional[str] = None,
	) -> AsyncIterator[str]:
		contents = []
		for msg in history or []:
			role = "user" if msg["role"] == "user" else "model"
			contents.append({"role": role, "parts": [{"text": msg["text"]}]})
		contents.append({"role": "user", "parts": [{"text": question}]})

		payload: dict = {"contents": contents}
		if system_prompt:
			payload["systemInstruction"] = {"parts": [{"text": system_prompt}]}

		headers = {
			"Content-Type": "application/json",
			"X-goog-api-key": self.api_key,
		}

		try:
			target_url = self.url.format(model=model)
			async with self._http.stream("POST", target_url, json=payload, headers=headers) as response:
				if response.status_code != 200:
					body = (await response.aread()).decode("utf-8", errors="replace")
					yield f"[LLM error {response.status_code}] {body}"
					return

				buffer = ""
				async for text_chunk in response.aiter_text(chunk_size=512):
					buffer += text_chunk

					while "{" in buffer:
						start = buffer.find("{")
						try:
							decoder = json.JSONDecoder()
							obj, index = decoder.raw_decode(buffer[start:])
						except json.JSONDecodeError:
							break

						if "candidates" in obj:
							try:
								fragment = obj["candidates"][0]["content"]["parts"][0]["text"]
								yield fragment
							except (KeyError, IndexError):
								pass

						buffer = buffer[start + index:]
		except Exception as e:
			logger.exception("Gemini stream failed")
			yield f"\n[LLM exception] {e}"

	async def get_models(self) -> List[str]:
		headers = {
			"Content-Type": "application/json",
			"X-goog-api-key": self.api_key,
		}
		try:
			response = await self._http.get(self.model_url, headers=headers)
			if response.status_code != 200:
				logger.error(f"Failed to get Gemini models: {response.status_code} {response.text}")
				return []
			data = response.json()
			# Google returns full names like "models/gemini-2.5-flash"; strip
			# the prefix so the value can be plugged into stream_chat directly.
			# Drop models that can't generate content (embeddings etc.) —
			# any generateContent-capable model also supports the
			# :streamGenerateContent endpoint, which Google no longer lists
			# in supportedGenerationMethods.
			result = []
			for m in data.get("models", []):
				name = m.get("name", "")
				methods = m.get("supportedGenerationMethods") or []
				if methods and "generateContent" not in methods:
					continue
				result.append(name.split("/", 1)[1] if "/" in name else name)
			return result
		except Exception as e:
			logger.exception("Error fetching Gemini models")
			return []
