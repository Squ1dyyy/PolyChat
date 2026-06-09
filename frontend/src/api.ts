import type {
  ChatPublic,
  ChatSearchHit,
  ChatWithMessages,
  LLMProviderInfo,
  MessagePublic,
  SettingsPublic,
  SettingsUpdate,
  TokenResponse,
} from "./types";

// В dev — префикс /api/v1: Vite-прокси (см. vite.config.ts) пробрасывает /api на
// FastAPI. В production здесь можно подставить полный URL бекенда + /api/v1.
const BASE = "/api/v1";

const TOKEN_KEY = "fastapi-chat:token";

export function getStoredToken(): string | null {
  return localStorage.getItem(TOKEN_KEY);
}

export function storeToken(token: string | null) {
  if (token) localStorage.setItem(TOKEN_KEY, token);
  else localStorage.removeItem(TOKEN_KEY);
}

// Колбэк «токен протух»: App подписывается и выбрасывает юзера на экран входа.
// Любой запрос (кроме /auth/*), получивший 401, дёргает его.
let onUnauthorized: (() => void) | null = null;

export function setUnauthorizedHandler(handler: (() => void) | null) {
  onUnauthorized = handler;
}

function handleUnauthorized(res: Response, path: string) {
  if (res.status === 401 && !path.startsWith("/auth/")) {
    storeToken(null);
    onUnauthorized?.();
  }
}

async function parseError(res: Response): Promise<string> {
  try {
    const body = await res.json();
    if (typeof body?.detail === "string") return body.detail;
    if (Array.isArray(body?.detail)) {
      // pydantic validation error
      return body.detail
        .map((e: { msg?: string; loc?: unknown[] }) => e.msg ?? "invalid")
        .join("; ");
    }
    return JSON.stringify(body);
  } catch {
    return `${res.status} ${res.statusText}`;
  }
}

async function jsonRequest<T>(
  path: string,
  init: RequestInit & { auth?: boolean } = {},
): Promise<T> {
  const headers = new Headers(init.headers);
  if (init.body !== undefined && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  if (init.auth) {
    const token = getStoredToken();
    if (token) headers.set("Authorization", `Bearer ${token}`);
  }
  const res = await fetch(BASE + path, { ...init, headers });
  if (!res.ok) {
    handleUnauthorized(res, path);
    throw new Error(await parseError(res));
  }
  return res.json() as Promise<T>;
}

export const api = {
  register(login: string, password: string) {
    return jsonRequest<TokenResponse>("/auth/register", {
      method: "POST",
      body: JSON.stringify({ login, password }),
    });
  },

  login(login: string, password: string) {
    return jsonRequest<TokenResponse>("/auth/login", {
      method: "POST",
      body: JSON.stringify({ login, password }),
    });
  },

  listChats() {
    return jsonRequest<ChatPublic[]>("/chats", { auth: true });
  },

  listProviders() {
    return jsonRequest<LLMProviderInfo[]>("/chats/providers", { auth: true });
  },

  searchChats(query: string, signal?: AbortSignal, limit = 10) {
    const params = new URLSearchParams({ q: query, limit: String(limit) });
    return jsonRequest<ChatSearchHit[]>(`/chats/search?${params}`, {
      auth: true,
      signal,
    });
  },

  createChat(title: string | null) {
    return jsonRequest<ChatPublic>("/chats", {
      method: "POST",
      auth: true,
      body: JSON.stringify({ title }),
    });
  },

  getChat(chatId: string) {
    return jsonRequest<ChatWithMessages>(`/chats/${chatId}`, { auth: true });
  },

  renameChat(chatId: string, title: string) {
    return jsonRequest<ChatPublic>(`/chats/${chatId}`, {
      method: "PATCH",
      auth: true,
      body: JSON.stringify({ title }),
    });
  },

  async deleteChat(chatId: string): Promise<void> {
    // 204 No Content — нечего парсить как JSON, поэтому идём мимо jsonRequest.
    const token = getStoredToken();
    const path = `/chats/${chatId}`;
    const res = await fetch(BASE + path, {
      method: "DELETE",
      headers: token ? { Authorization: `Bearer ${token}` } : undefined,
    });
    if (!res.ok) {
      handleUnauthorized(res, path);
      throw new Error(await parseError(res));
    }
  },

  getSettings() {
    return jsonRequest<SettingsPublic>("/settings", { auth: true });
  },

  updateSettings(payload: SettingsUpdate) {
    return jsonRequest<SettingsPublic>("/settings", {
      method: "PUT",
      auth: true,
      body: JSON.stringify(payload),
    });
  },

  postMessage(chatId: string, text: string) {
    return jsonRequest<MessagePublic>(`/chats/${chatId}/messages`, {
      method: "POST",
      auth: true,
      body: JSON.stringify({ text }),
    });
  },

  /**
   * Стрим ответа ассистента через SSE.
   *
   * `onDelta` вызывается на каждый кусок текста; промис резолвится, когда сервер
   * прислал `{"done": true}` или закрыл соединение.
   */
  streamAssistant(
    chatId: string,
    text: string,
    onDelta: (delta: string) => void,
    signal?: AbortSignal,
    provider?: string | null,
    model?: string | null,
  ): Promise<void> {
    const qs = providerModelQuery(provider, model);
    return streamSSE(
      `/chats/${chatId}/stream${qs}`,
      { body: JSON.stringify({ text }), signal },
      onDelta,
    );
  },

  /**
   * Сжатие истории чата: бэкенд стримит summary по SSE и по завершении сам
   * сохраняет его как system-сообщение — новую границу контекста для LLM.
   */
  compactChat(
    chatId: string,
    onDelta: (delta: string) => void,
    signal?: AbortSignal,
    provider?: string | null,
    model?: string | null,
  ): Promise<void> {
    const qs = providerModelQuery(provider, model);
    return streamSSE(`/chats/${chatId}/compact${qs}`, { signal }, onDelta);
  },
};

function providerModelQuery(
  provider?: string | null,
  model?: string | null,
): string {
  const params = new URLSearchParams();
  if (provider) params.set("provider", provider);
  if (model) params.set("model", model);
  return params.toString() ? `?${params}` : "";
}

/**
 * POST + чтение `text/event-stream` руками.
 *
 * EventSource не используется: API ожидает POST и требует Authorization-
 * заголовок, ни то ни другое EventSource не поддерживает. Поэтому читаем
 * поток через fetch + ReadableStream и парсим формат SSE.
 */
async function streamSSE(
  path: string,
  init: { body?: string; signal?: AbortSignal },
  onDelta: (delta: string) => void,
): Promise<void> {
  const token = getStoredToken();
  const res = await fetch(BASE + path, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Accept: "text/event-stream",
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
    body: init.body,
    signal: init.signal,
  });
  if (!res.ok || !res.body) {
    handleUnauthorized(res, path);
    throw new Error(await parseError(res));
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder("utf-8");
  let buf = "";

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buf += decoder.decode(value, { stream: true });

    // SSE отделяет события двойным переводом строки.
    let sep: number;
    while ((sep = buf.indexOf("\n\n")) !== -1) {
      const rawEvent = buf.slice(0, sep);
      buf = buf.slice(sep + 2);

      // У события могут быть несколько `data:` строк; нас интересует склейка.
      const dataLines = rawEvent
        .split("\n")
        .filter((l) => l.startsWith("data:"))
        .map((l) => l.slice(5).replace(/^ /, ""));
      if (dataLines.length === 0) continue;

      const payload = dataLines.join("\n");
      try {
        const obj = JSON.parse(payload) as {
          delta?: string;
          done?: boolean;
          error?: string;
        };
        if (obj.error) throw new Error(obj.error);
        if (obj.done) return;
        if (obj.delta) onDelta(obj.delta);
      } catch (e) {
        // Не-JSON или ошибка парсинга — просто пробрасываем, чтобы UI показал.
        if (e instanceof SyntaxError) continue;
        throw e;
      }
    }
  }
}
