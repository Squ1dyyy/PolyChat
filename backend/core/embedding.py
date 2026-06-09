"""
Adaptive embedding service.

Model and dimension are configured via config.EMBEDDING_MODEL_NAME and
config.EMBEDDING_DIM. The E5 family requires a "query: " / "passage: "
prefix, which is applied automatically for models whose name contains "e5".
"""

import asyncio
import os
from typing import Union

from config import config  # noqa: E402

_HF_HOME = os.environ.get("HF_HOME")
if _HF_HOME:
	os.environ.setdefault("HF_HUB_CACHE", os.path.join(_HF_HOME, "hub"))

import torch  # noqa: E402
from sentence_transformers import SentenceTransformer, util  # noqa: E402


def _needs_e5_prefix(model_name: str) -> bool:
	"""Return True for E5-family models that expect a query/passage prefix."""
	return "e5" in model_name.lower()


class EmbeddingService:
	def __init__(self, model_name: str = None):
		self.model_name = model_name or config.EMBEDDING_MODEL_NAME
		self.expected_dim = config.EMBEDDING_DIM
		self._use_e5_prefix = _needs_e5_prefix(self.model_name)

		device = "cuda" if torch.cuda.is_available() else "cpu"
		self.model = SentenceTransformer(self.model_name, device=device)

		actual_dim = self.model.get_sentence_embedding_dimension()
		if actual_dim != self.expected_dim:
			raise RuntimeError(
				f"EmbeddingService: model '{self.model_name}' produces {actual_dim}-dim "
				f"vectors, but config.EMBEDDING_DIM={self.expected_dim}. "
				f"Update .env or pass matching model."
			)

		self.storage = []

	def _apply_prefix(self, texts: Union[str, list], is_query: bool) -> Union[str, list]:
		"""Apply the E5 prefix if the model requires one."""
		if not self._use_e5_prefix:
			return texts
		prefix = "query: " if is_query else "passage: "
		if isinstance(texts, str):
			return prefix + texts
		return [prefix + t for t in texts]

	def _sync_encode(self, texts: Union[str, list], is_query: bool) -> torch.Tensor:
		prepared = self._apply_prefix(texts, is_query)
		embeddings = self.model.encode(
			prepared, normalize_embeddings=True, convert_to_tensor=True
		)
		if isinstance(texts, str) and embeddings.ndim > 1:
			embeddings = embeddings.squeeze(0)
		return embeddings

	async def get_embeddings(
		self, texts: Union[str, list], is_query: bool = False
	) -> torch.Tensor:
		"""Return normalized embeddings. Set is_query=True for search queries."""
		return await asyncio.to_thread(self._sync_encode, texts, is_query)

	async def compute_similarity(self, text1: str, text2: str) -> float:
		embeddings = await self.get_embeddings([text1, text2], is_query=False)
		return util.cos_sim(embeddings[0], embeddings[1]).item()

	async def save_to_memory(self, item_id: int, text: str, metadata: dict = None):
		vector = await self.get_embeddings(text, is_query=False)
		self.storage.append({
			"id": item_id,
			"text": text,
			"vector": vector,
			"metadata": metadata or {},
		})

	async def search_in_memory(self, query_text: str, limit: int = 2):
		if not self.storage:
			return []
		query_vector = await self.get_embeddings(query_text, is_query=True)
		all_vectors = torch.stack([item["vector"] for item in self.storage])
		cosine_scores = util.cos_sim(query_vector, all_vectors)[0]
		top_results = torch.topk(cosine_scores, k=min(limit, len(self.storage)))

		results = []
		for score, idx in zip(top_results.values, top_results.indices):
			item = self.storage[idx.item()]
			results.append({
				"id": item["id"],
				"score": score.item(),
				"text": item["text"],
				"metadata": item["metadata"],
			})
		return results
