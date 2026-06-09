from enum import Enum


class UrlsEnum(Enum):
	GEMINI = "https://generativelanguage.googleapis.com/v1beta/models/{model}:streamGenerateContent?alt=sse"
	GROQ = "https://api.groq.com/openai/v1/chat/completions"


class UrlsModelEnum(Enum):
	GEMINI = "https://generativelanguage.googleapis.com/v1beta/models"
	GROQ = "https://api.groq.com/openai/v1/models"


class LLMProvider(str, Enum):
	GEMINI = "gemini"
	GROQ = "groq"

	@property
	def label(self) -> str:
		return _PROVIDER_LABELS.get(self, self.value)


_PROVIDER_LABELS: dict[LLMProvider, str] = {
	LLMProvider.GEMINI: "Google Gemini",
	LLMProvider.GROQ: "Groq",
}
