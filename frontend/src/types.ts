// Зеркалят backend/schemas — менять синхронно с Pydantic-моделями.

export interface UserPublic {
  id: string;
  login: string;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
  user: UserPublic;
}

export interface ChatPublic {
  id: string;
  title: string;
  created_at: string;
  ai_assistant_id: string | null;
}

export interface MessagePublic {
  id: string;
  chat_id: string;
  role: string; // "user" | "assistant"
  sender_id: string | null;
  ai_assistant_id: string | null;
  text: string;
  created_at: string;
}

export interface ChatWithMessages extends ChatPublic {
  messages: MessagePublic[];
}

export interface LLMProviderInfo {
  id: string; // "gemini" | "groq" | …
  label: string;
  models: string[];
}

export interface SettingsPublic {
  llm_provider: string | null;
  gemini_api_key_set: boolean;
  groq_api_key_set: boolean;
  gemini_api_key_hint: string | null;
  groq_api_key_hint: string | null;
}

export interface SettingsUpdate {
  llm_provider?: string | null;
  gemini_api_key?: string;
  groq_api_key?: string;
}

export interface ChatSearchHit extends ChatPublic {
  // Косинусная similarity; 1.0 — идеальное совпадение.
  score: number;
  // Самое релевантное сообщение из чата — превью того, что сматчилось.
  snippet: string;
  snippet_role: string; // "user" | "assistant" | "system"
}
