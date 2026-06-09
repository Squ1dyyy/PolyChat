from abc import ABC, abstractmethod
from typing import AsyncIterator, List, Optional


class BaseLLMClient(ABC):
	@abstractmethod
	async def stream_chat(
			self,
			question: str,
			model: str,
			history: Optional[List[dict]] = None,
			system_prompt: Optional[str] = None,

	) -> AsyncIterator[str]:
		"""Stream an LLM response in chunks."""
		pass

	@abstractmethod
	async def get_models(self) -> List[str]:
		pass
