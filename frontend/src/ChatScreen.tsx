import {
  memo,
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type FormEvent,
  type KeyboardEvent,
} from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import rehypeHighlight from "rehype-highlight";
import "highlight.js/styles/github-dark.css";
import { api } from "./api";
import SettingsModal from "./SettingsModal";
import type {
  ChatPublic,
  ChatSearchHit,
  LLMProviderInfo,
  MessagePublic,
  UserPublic,
} from "./types";

// Какой LLM-провайдер / модель последний раз выбирал юзер — чтобы переживало F5.
const PROVIDER_KEY = "fastapi-chat:provider";
const MODEL_KEY = "fastapi-chat:model";

interface Props {
  user: UserPublic;
  onLogout: () => void;
}

// Локальные сообщения могут быть в двух состояниях: уже сохранённые в БД (у них
// есть серверный id и created_at) или "оптимистичные" — отрисованные сразу до
// ответа сервера. У последних id начинается с "local-" чтобы не конфликтовать
// с UUID из бекенда.
type LocalMessage = MessagePublic & { pending?: boolean };

function tempId(prefix: string): string {
  return `local-${prefix}-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
}

export default function ChatScreen({ user, onLogout }: Props) {
  const [chats, setChats] = useState<ChatPublic[]>([]);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [messages, setMessages] = useState<LocalMessage[]>([]);
  const [input, setInput] = useState("");
  const [streaming, setStreaming] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [loadingChats, setLoadingChats] = useState(true);

  // Выбор LLM-провайдера и конкретной модели. Список приходит с бекенда
  // (/chats/providers — провайдер + его модели), а выбор переживает F5
  // через localStorage.
  const [providers, setProviders] = useState<LLMProviderInfo[]>([]);
  const [provider, setProvider] = useState<string | null>(() =>
    localStorage.getItem(PROVIDER_KEY),
  );
  const [model, setModel] = useState<string | null>(() =>
    localStorage.getItem(MODEL_KEY),
  );
  const [modelPickerOpen, setModelPickerOpen] = useState(false);
  const [settingsOpen, setSettingsOpen] = useState(false);

  // Состояние мобильного сайдбара. На узких экранах он становится off-canvas
  // drawer'ом и открывается burger-кнопкой. На больших — open-флаг просто
  // игнорируется CSS-медиазапросом, сайдбар всегда виден.
  const [sidebarOpen, setSidebarOpen] = useState(false);

  // Поиск.
  const [searchQuery, setSearchQuery] = useState("");
  const [searchResults, setSearchResults] = useState<ChatSearchHit[] | null>(
    null,
  );
  const [searching, setSearching] = useState(false);

  const listEndRef = useRef<HTMLDivElement | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);
  // In-flight «Новый чат»: пока запрос летит, повторные клики не идут на
  // бэкенд, а ждут тот же промис. Без этого быстрые double-clicks могут
  // обогнать друг друга и создать дубли (advisory-lock на бэке тоже их
  // ловит, но возвращает разные новые чаты — пользователю это не нужно).
  const createChatInFlightRef = useRef<Promise<ChatPublic> | null>(null);
  // Контроллер для текущего поискового fetch — отменяем при наборе следующего
  // символа, чтобы поздний ответ не "перебил" свежий.
  const searchAbortRef = useRef<AbortController | null>(null);

  // Загружаем список чатов при монтировании.
  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const cs = await api.listChats();
        if (cancelled) return;
        setChats(cs);
        if (cs.length > 0) setActiveId(cs[0].id);
      } catch (e) {
        setError(e instanceof Error ? e.message : String(e));
      } finally {
        if (!cancelled) setLoadingChats(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  // Загрузка LLM-провайдеров: на маунте и повторно после сохранения ключей в
  // настройках (бэкенд сбрасывает кэш моделей — список мог измениться).
  const loadProviders = useCallback(async () => {
    try {
      const list = await api.listProviders();
      setProviders(list);

      // Резолвим провайдера: сохранённый, если он всё ещё есть и у него есть
      // модели; иначе — первый провайдер с непустым списком моделей.
      const savedProv = localStorage.getItem(PROVIDER_KEY);
      const savedModel = localStorage.getItem(MODEL_KEY);
      const usable = list.filter((p) => p.models.length > 0);
      const provInList =
        (savedProv && usable.find((p) => p.id === savedProv)) ||
        usable[0] ||
        null;

      setProvider(provInList ? provInList.id : null);
      // Резолвим модель: сохранённая, если она есть в моделях выбранного
      // провайдера; иначе — первая доступная модель этого провайдера.
      setModel(
        provInList
          ? savedModel && provInList.models.includes(savedModel)
            ? savedModel
            : provInList.models[0]
          : null,
      );
    } catch (e) {
      // Не критично: бэкенд решит дефолт сам, селектор просто останется пуст.
      console.warn("listProviders failed", e);
    }
  }, []);

  useEffect(() => {
    loadProviders();
  }, [loadProviders]);

  // Сохраняем выбор провайдера/модели между сессиями.
  useEffect(() => {
    if (provider) localStorage.setItem(PROVIDER_KEY, provider);
  }, [provider]);
  useEffect(() => {
    if (model) localStorage.setItem(MODEL_KEY, model);
  }, [model]);

  // Esc закрывает попап выбора модели.
  useEffect(() => {
    if (!modelPickerOpen) return;
    const onKey = (e: globalThis.KeyboardEvent) => {
      if (e.key === "Escape") setModelPickerOpen(false);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [modelPickerOpen]);

  // Колбэк выбора модели в попапе: проставляем провайдера и модель разом.
  const pickModel = useCallback((providerId: string, modelId: string) => {
    setProvider(providerId);
    setModel(modelId);
    setModelPickerOpen(false);
  }, []);

  const activeProviderInfo = useMemo(
    () => providers.find((p) => p.id === provider) ?? null,
    [providers, provider],
  );

  // При смене активного чата подтягиваем его сообщения.
  useEffect(() => {
    if (!activeId) {
      setMessages([]);
      return;
    }
    let cancelled = false;
    (async () => {
      try {
        const chat = await api.getChat(activeId);
        if (!cancelled) setMessages(chat.messages);
      } catch (e) {
        if (!cancelled)
          setError(e instanceof Error ? e.message : String(e));
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [activeId]);

  // Автоскролл к низу при появлении/изменении сообщений.
  useEffect(() => {
    listEndRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages]);

  // Авто-рост textarea: высота подстраивается под содержимое, максимум —
  // ограничен через max-height в CSS, дальше внутри появится скролл.
  // Приём: сначала "auto", чтобы scrollHeight посчитался от пустого состояния,
  // потом фиксируем по реальному содержимому.
  useEffect(() => {
    const el = textareaRef.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${el.scrollHeight}px`;
  }, [input]);

  // Дебаунсенный семантический поиск по чатам.
  useEffect(() => {
    const q = searchQuery.trim();
    if (!q) {
      // Пустой запрос — отменяем in-flight поиск и возвращаем обычный список.
      searchAbortRef.current?.abort();
      searchAbortRef.current = null;
      setSearchResults(null);
      setSearching(false);
      return;
    }

    // 300 мс — баланс между отзывчивостью и количеством походов на embedder
    // (каждый запрос — GPU-инференс, не бесплатно).
    const timer = setTimeout(async () => {
      // Отменяем предыдущий поиск, если он ещё в полёте.
      searchAbortRef.current?.abort();
      const controller = new AbortController();
      searchAbortRef.current = controller;
      setSearching(true);
      try {
        const hits = await api.searchChats(q, controller.signal);
        if (!controller.signal.aborted) setSearchResults(hits);
      } catch (e) {
        // AbortError — нормальная отмена, не показываем.
        if ((e as Error).name === "AbortError") return;
        setError(e instanceof Error ? e.message : String(e));
      } finally {
        if (!controller.signal.aborted) setSearching(false);
      }
    }, 300);

    return () => clearTimeout(timer);
  }, [searchQuery]);

  const activeChat = useMemo(
    () => chats.find((c) => c.id === activeId) ?? null,
    [chats, activeId],
  );

  // Выбор чата на мобиле должен сразу схлопывать drawer — иначе юзер ткнул
  // в чат и продолжает упираться в перекрывающую панель.
  const selectChat = useCallback((id: string) => {
    setActiveId(id);
    setSidebarOpen(false);
  }, []);

  const createChat = useCallback(async () => {
    setError(null);
    try {
      // Если уже есть in-flight запрос — переиспользуем его, не плодим новый.
      const pending =
        createChatInFlightRef.current ?? api.createChat(null);
      createChatInFlightRef.current = pending;
      const chat = await pending;
      // Бэкенд переиспользует пустой untitled-чат, если такой уже есть.
      // Поэтому ставим в начало списка только если это реально новый id —
      // иначе просто переключаемся на существующий.
      setChats((prev) =>
        prev.some((c) => c.id === chat.id) ? prev : [chat, ...prev],
      );
      setActiveId(chat.id);
      setMessages([]);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      createChatInFlightRef.current = null;
    }
  }, []);

  const renameChat = useCallback(
    async (chatId: string, newTitle: string) => {
      const trimmed = newTitle.trim();
      const current = chats.find((c) => c.id === chatId);
      if (!current) return;
      // Бэкенд сам нормализует пустую строку в "untitled", но если визуально
      // ничего не поменялось — не дёргаем сервер.
      if (trimmed === current.title) return;
      // Оптимистично подменяем название в списке.
      const optimistic = trimmed || current.title;
      setChats((prev) =>
        prev.map((c) => (c.id === chatId ? { ...c, title: optimistic } : c)),
      );
      try {
        const updated = await api.renameChat(chatId, trimmed || " ");
        setChats((prev) =>
          prev.map((c) => (c.id === chatId ? { ...c, ...updated } : c)),
        );
      } catch (e) {
        // Откатываем оптимистичное изменение.
        setChats((prev) =>
          prev.map((c) =>
            c.id === chatId ? { ...c, title: current.title } : c,
          ),
        );
        setError(e instanceof Error ? e.message : String(e));
      }
    },
    [chats],
  );

  const deleteChat = useCallback(
    async (chatId: string) => {
      const target = chats.find((c) => c.id === chatId);
      if (!target) return;
      const ok = window.confirm(
        `Удалить чат «${target.title}»? Это действие необратимо — все сообщения тоже пропадут.`,
      );
      if (!ok) return;

      // Оптимистично выкидываем из списка.
      const prevChats = chats;
      const remaining = chats.filter((c) => c.id !== chatId);
      setChats(remaining);
      if (activeId === chatId) {
        setActiveId(remaining[0]?.id ?? null);
        setMessages([]);
      }

      try {
        await api.deleteChat(chatId);
      } catch (e) {
        // Откат.
        setChats(prevChats);
        setError(e instanceof Error ? e.message : String(e));
      }
    },
    [chats, activeId],
  );

  // Если чатов нет — создаём первый автоматически при первой отправке.
  // createChat на бэке может вернуть уже существующий пустой untitled-чат,
  // поэтому здесь тоже дедуплицируем и разделяем in-flight промис с createChat.
  async function ensureChat(): Promise<string> {
    if (activeId) return activeId;
    const pending = createChatInFlightRef.current ?? api.createChat(null);
    createChatInFlightRef.current = pending;
    try {
      const chat = await pending;
      setChats((prev) =>
        prev.some((c) => c.id === chat.id) ? prev : [chat, ...prev],
      );
      setActiveId(chat.id);
      return chat.id;
    } finally {
      createChatInFlightRef.current = null;
    }
  }

  // Команда /compact (или просто "compact") — не сообщение: запускает сжатие
  // истории чата. Бэкенд стримит summary и сохраняет его system-сообщением.
  async function runCompact() {
    if (!activeId) {
      setError("Нечего сжимать — выберите чат с историей.");
      return;
    }
    const chatId = activeId;

    const summaryTempId = tempId("system");
    setMessages((prev) => [
      ...prev,
      {
        id: summaryTempId,
        chat_id: chatId,
        role: "system",
        sender_id: null,
        ai_assistant_id: null,
        text: "",
        created_at: new Date().toISOString(),
        pending: true,
      },
    ]);

    setStreaming(true);
    const controller = new AbortController();
    abortRef.current = controller;

    try {
      await api.compactChat(
        chatId,
        (delta) => {
          setMessages((prev) =>
            prev.map((m) =>
              m.id === summaryTempId ? { ...m, text: m.text + delta } : m,
            ),
          );
        },
        controller.signal,
        provider,
        model,
      );
      setMessages((prev) =>
        prev.map((m) =>
          m.id === summaryTempId ? { ...m, pending: false } : m,
        ),
      );
    } catch (err) {
      if ((err as Error).name === "AbortError") {
        // Прерванный compact не сохранится осмысленно — убираем плейсхолдер.
        setMessages((prev) => prev.filter((m) => m.id !== summaryTempId));
      } else {
        setError(err instanceof Error ? err.message : String(err));
        setMessages((prev) => prev.filter((m) => m.id !== summaryTempId));
      }
    } finally {
      setStreaming(false);
      abortRef.current = null;
    }
  }

  async function sendMessage(e?: FormEvent) {
    e?.preventDefault();
    const text = input.trim();
    if (!text || streaming) return;
    setError(null);
    setInput("");

    // Команды перехватываем до отправки на бэкенд как сообщения.
    if (/^\/?compact$/i.test(text)) {
      await runCompact();
      return;
    }

    const chatId = await ensureChat().catch((err) => {
      setError(err instanceof Error ? err.message : String(err));
      return null;
    });
    if (!chatId) return;

    // Оптимистично рисуем сообщение пользователя.
    const userTempId = tempId("user");
    const userMsg: LocalMessage = {
      id: userTempId,
      chat_id: chatId,
      role: "user",
      sender_id: user.id,
      ai_assistant_id: null,
      text,
      created_at: new Date().toISOString(),
      pending: true,
    };
    setMessages((prev) => [...prev, userMsg]);

    // Плейсхолдер ассистента — будем дописывать чанки.
    const assistantTempId = tempId("assistant");
    setMessages((prev) => [
      ...prev,
      {
        id: assistantTempId,
        chat_id: chatId,
        role: "assistant",
        sender_id: null,
        ai_assistant_id: null,
        text: "",
        created_at: new Date().toISOString(),
        pending: true,
      },
    ]);

    setStreaming(true);
    const controller = new AbortController();
    abortRef.current = controller;

    try {
      // Сохраняем юзер-сообщение в БД. /stream его НЕ пишет (раньше писал —
      // получались дубли), поэтому без этого вызова история диалога потерялась
      // бы между перезагрузками.
      await api.postMessage(chatId, text).then((saved) => {
        setMessages((prev) =>
          prev.map((m) =>
            m.id === userTempId ? { ...saved, pending: false } : m,
          ),
        );
      });

      await api.streamAssistant(
        chatId,
        text,
        (delta) => {
          setMessages((prev) =>
            prev.map((m) =>
              m.id === assistantTempId
                ? { ...m, text: m.text + delta }
                : m,
            ),
          );
        },
        controller.signal,
        provider,
        model,
      );

      // По завершении стрима снимаем pending, чтобы исчез "печатает…" курсор.
      setMessages((prev) =>
        prev.map((m) =>
          m.id === assistantTempId ? { ...m, pending: false } : m,
        ),
      );

      // Бэкенд после третьего сообщения юзера в фоне генерит заголовок чата.
      // Тайминг не предсказуем (Groq + embedding ~0.5-2с), поэтому даём паузу
      // и подтягиваем свежий список — если title изменился, увидим обновление.
      setTimeout(() => {
        api.listChats().then(setChats).catch(() => {});
      }, 2500);
    } catch (err) {
      if ((err as Error).name === "AbortError") {
        setMessages((prev) =>
          prev.map((m) =>
            m.id === assistantTempId
              ? { ...m, pending: false, text: m.text + " …(прервано)" }
              : m,
          ),
        );
      } else {
        setError(err instanceof Error ? err.message : String(err));
        setMessages((prev) => prev.filter((m) => m.id !== assistantTempId));
      }
    } finally {
      setStreaming(false);
      abortRef.current = null;
    }
  }

  function stopStreaming() {
    abortRef.current?.abort();
  }

  function onKey(e: KeyboardEvent<HTMLTextAreaElement>) {
    // Enter — отправить, Shift+Enter — перевод строки.
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      sendMessage();
    }
  }

  return (
    <div className={`chat-shell ${sidebarOpen ? "sidebar-open" : ""}`}>
      {/* Backdrop появляется только на мобильных (см. CSS) и схлопывает drawer */}
      <div
        className="sidebar-backdrop"
        onClick={() => setSidebarOpen(false)}
        aria-hidden="true"
      />
      <aside className="sidebar">
        <div className="sidebar-head">
          <div className="brand">FastAPI Chat</div>
          <button
            className="ghost-btn"
            onClick={onLogout}
            title="Выйти"
            aria-label="Выйти"
          >
            ⎋
          </button>
        </div>

        <button className="new-chat-btn" onClick={createChat}>
          <span className="plus">+</span> Новый чат
        </button>

        <div className="search-box">
          <input
            type="text"
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            placeholder="🔎 Поиск по смыслу…"
            aria-label="Семантический поиск чатов"
          />
          {searchQuery && (
            <button
              type="button"
              className="search-clear"
              onClick={() => setSearchQuery("")}
              title="Очистить"
              aria-label="Очистить поиск"
            >
              ✕
            </button>
          )}
        </div>

        <div className="chat-list">
          {/* Состояние 1: загрузка стартового списка */}
          {loadingChats && !searchResults && (
            <div className="muted">Загрузка…</div>
          )}

          {/* Состояние 2: режим поиска */}
          {searchResults !== null ? (
            <>
              {searching && (
                <div className="muted small">Ищу по смыслу…</div>
              )}
              {!searching && searchResults.length === 0 && (
                <div className="muted small">Ничего не нашлось.</div>
              )}
              {searchResults.map((hit) => (
                <ChatListItem
                  key={hit.id}
                  chat={hit}
                  active={hit.id === activeId}
                  score={hit.score}
                  snippet={hit.snippet}
                  snippetRole={hit.snippet_role}
                  onSelect={() => selectChat(hit.id)}
                  onRename={(title) => renameChat(hit.id, title)}
                  onDelete={() => deleteChat(hit.id)}
                />
              ))}
            </>
          ) : (
            <>
              {!loadingChats && chats.length === 0 && (
                <div className="muted small">Чатов пока нет.</div>
              )}
              {chats.map((c) => (
                <ChatListItem
                  key={c.id}
                  chat={c}
                  active={c.id === activeId}
                  onSelect={() => selectChat(c.id)}
                  onRename={(title) => renameChat(c.id, title)}
                  onDelete={() => deleteChat(c.id)}
                />
              ))}
            </>
          )}
        </div>

        <div className="sidebar-foot">
          <div className="who">@{user.login}</div>
          <button
            className="ghost-btn"
            onClick={() => setSettingsOpen(true)}
            title="Настройки"
            aria-label="Настройки"
          >
            ⚙
          </button>
        </div>
      </aside>

      <main className="main">
        <header className="main-head">
          <button
            className="burger-btn"
            onClick={() => setSidebarOpen((v) => !v)}
            aria-label={sidebarOpen ? "Закрыть меню" : "Открыть меню"}
            title="Меню"
          >
            ☰
          </button>
          {activeChat ? (
            <EditableTitle
              key={activeChat.id}
              title={activeChat.title}
              onRename={(t) => renameChat(activeChat.id, t)}
            />
          ) : (
            <div className="active-title muted">
              Выберите или создайте чат
            </div>
          )}
          {providers.length > 0 && (
            <div className="provider-picker" title="Выбор LLM-модели">
              <span className="provider-picker-label">Модель:</span>
              <button
                type="button"
                className="provider-select"
                onClick={() => setModelPickerOpen(true)}
                disabled={streaming}
              >
                <span className="provider-select-label">
                  {activeProviderInfo?.label ?? "—"}
                </span>
                {model && (
                  <span className="provider-select-model">{model}</span>
                )}
                <span className="provider-select-caret">▾</span>
              </button>
            </div>
          )}
        </header>

        <div className="messages" key={activeId ?? "empty"}>
          {messages.length === 0 && (
            <div className="empty">
              <div className="empty-emoji">💬</div>
              <div>Начните разговор — напишите что-нибудь ниже.</div>
            </div>
          )}
          {messages.map((m) => (
            <MessageBubble key={m.id} msg={m} />
          ))}
          <div ref={listEndRef} />
        </div>

        {error && (
          <div className="banner-error" onClick={() => setError(null)}>
            {error} <span className="muted">— нажмите чтобы скрыть</span>
          </div>
        )}

        <form className="composer" onSubmit={sendMessage}>
          <textarea
            ref={textareaRef}
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={onKey}
            rows={1}
            disabled={streaming}
          />
          {streaming ? (
            <button
              type="button"
              className="primary-btn stop"
              onClick={stopStreaming}
            >
              ■ <span className="btn-label">Стоп</span>
            </button>
          ) : (
            <button
              type="submit"
              className="primary-btn"
              disabled={!input.trim()}
            >
              ▶ <span className="btn-label">Отправить</span>
            </button>
          )}
        </form>
      </main>

      {modelPickerOpen && (
        <ModelPicker
          providers={providers}
          activeProvider={provider}
          activeModel={model}
          onPick={pickModel}
          onClose={() => setModelPickerOpen(false)}
        />
      )}

      {settingsOpen && (
        <SettingsModal
          onClose={() => setSettingsOpen(false)}
          onSaved={loadProviders}
        />
      )}
    </div>
  );
}

function ModelPicker({
  providers,
  activeProvider,
  activeModel,
  onPick,
  onClose,
}: {
  providers: LLMProviderInfo[];
  activeProvider: string | null;
  activeModel: string | null;
  onPick: (providerId: string, modelId: string) => void;
  onClose: () => void;
}) {
  return (
    <div
      className="model-picker-overlay"
      role="dialog"
      aria-modal="true"
      aria-label="Выбор модели"
      onClick={onClose}
    >
      <div className="model-picker" onClick={(e) => e.stopPropagation()}>
        <header className="model-picker-header">
          <h3>Выберите модель</h3>
          <button
            type="button"
            className="model-picker-close"
            onClick={onClose}
            aria-label="Закрыть"
          >
            ✕
          </button>
        </header>
        <div className="model-picker-body">
          {providers.map((p) => (
            <section className="model-picker-group" key={p.id}>
              <h4 className="model-picker-group-label">{p.label}</h4>
              {p.models.length === 0 ? (
                <div className="model-picker-empty">
                  Нет моделей (не настроен API-ключ?)
                </div>
              ) : (
                <ul className="model-picker-list">
                  {p.models.map((m) => {
                    const active =
                      activeProvider === p.id && activeModel === m;
                    return (
                      <li key={m}>
                        <button
                          type="button"
                          className={
                            "model-picker-item" + (active ? " active" : "")
                          }
                          onClick={() => onPick(p.id, m)}
                        >
                          <span className="model-picker-item-name">{m}</span>
                          {active && (
                            <span className="model-picker-item-check">✓</span>
                          )}
                        </button>
                      </li>
                    );
                  })}
                </ul>
              )}
            </section>
          ))}
        </div>
      </div>
    </div>
  );
}

function ChatListItem({
  chat,
  active,
  score,
  snippet,
  snippetRole,
  onSelect,
  onRename,
  onDelete,
}: {
  chat: ChatPublic;
  active: boolean;
  score?: number;
  snippet?: string;
  snippetRole?: string;
  onSelect: () => void;
  onRename: (title: string) => void | Promise<void>;
  onDelete: () => void | Promise<void>;
}) {
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(chat.title);
  const inputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    if (editing) {
      // Автофокус + выделить весь текст, чтобы можно было сразу начать печатать.
      inputRef.current?.focus();
      inputRef.current?.select();
    }
  }, [editing]);

  // Если родительский title изменился (например, бэкенд нормализовал пустую
  // строку в "untitled"), синхронизируем драфт.
  useEffect(() => {
    if (!editing) setDraft(chat.title);
  }, [chat.title, editing]);

  function commit() {
    setEditing(false);
    onRename(draft);
  }

  function cancel() {
    setEditing(false);
    setDraft(chat.title);
  }

  return (
    <div className={`chat-item ${active ? "active" : ""}`}>
      <button
        className="chat-item-main"
        onClick={onSelect}
        onDoubleClick={(e) => {
          // Двойной клик — режим переименования. Не даём ему всплыть и снова
          // переключить активный чат.
          e.stopPropagation();
          setEditing(true);
        }}
      >
        {editing ? (
          <input
            ref={inputRef}
            className="chat-title-input"
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter") {
                e.preventDefault();
                commit();
              } else if (e.key === "Escape") {
                e.preventDefault();
                cancel();
              }
            }}
            onBlur={commit}
            // Клик/double-click внутри input не должны попадать на родительскую
            // кнопку (иначе она снова "выберет" чат и закроет редактирование).
            onClick={(e) => e.stopPropagation()}
            onDoubleClick={(e) => e.stopPropagation()}
            maxLength={200}
          />
        ) : (
          <div className="chat-title" title="Двойной клик — переименовать">
            {chat.title || "untitled"}
          </div>
        )}
        <div className="chat-date">
          {new Date(chat.created_at).toLocaleString()}
        </div>
        {snippet && (
          <div className="chat-snippet" title={snippet}>
            <span className={`snippet-role role-${snippetRole}`}>
              {snippetRole === "user"
                ? "🧑"
                : snippetRole === "assistant"
                  ? "✨"
                  : "•"}
            </span>{" "}
            {snippet}
          </div>
        )}
        {score !== undefined && <ScoreBar score={score} />}
      </button>
      <button
        className="chat-delete-btn"
        title="Удалить чат"
        aria-label="Удалить чат"
        onClick={(e) => {
          e.stopPropagation();
          onDelete();
        }}
      >
        ✕
      </button>
    </div>
  );
}

function ScoreBar({ score }: { score: number }) {
  // Косинусная similarity нормализованных эмбеддингов ∈ [-1, 1], но на практике
  // для осмысленных запросов попадает в ~[0, 1]. Клампим, чтобы полоска не
  // вылезала за рамки на редких отрицательных score-ах.
  const pct = Math.max(0, Math.min(1, score)) * 100;
  return (
    <div
      className="score-bar"
      title={`Похожесть: ${score.toFixed(3)}`}
      aria-label={`Похожесть ${(score * 100).toFixed(0)}%`}
    >
      <div className="score-bar-fill" style={{ width: `${pct}%` }} />
    </div>
  );
}

function EditableTitle({
  title,
  onRename,
}: {
  title: string;
  onRename: (newTitle: string) => void | Promise<void>;
}) {
  // Тот же UX, что у пунктов сайдбара: двойной клик → input, Enter — сохранить,
  // Esc — отмена, blur тоже коммитит. Локальный draft синхронизируется с
  // внешним title, если он поменялся (например, авто-генерацией с бэкенда).
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(title);
  const inputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    if (editing) {
      inputRef.current?.focus();
      inputRef.current?.select();
    }
  }, [editing]);

  useEffect(() => {
    if (!editing) setDraft(title);
  }, [title, editing]);

  function commit() {
    setEditing(false);
    onRename(draft);
  }

  function cancel() {
    setEditing(false);
    setDraft(title);
  }

  if (editing) {
    return (
      <input
        ref={inputRef}
        className="active-title-input"
        value={draft}
        onChange={(e) => setDraft(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter") {
            e.preventDefault();
            commit();
          } else if (e.key === "Escape") {
            e.preventDefault();
            cancel();
          }
        }}
        onBlur={commit}
        maxLength={200}
      />
    );
  }

  return (
    <div
      className="active-title editable"
      title="Двойной клик — переименовать"
      onDoubleClick={() => setEditing(true)}
    >
      {title || "untitled"}
    </div>
  );
}

function MessageBubble({ msg }: { msg: LocalMessage }) {
  const isUser = msg.role === "user";

  // System-сообщения — это summary после /compact: рисуем компактной плашкой
  // по центру, а не пузырём диалога.
  if (msg.role === "system") {
    return (
      <div className="row row-system">
        <div className="bubble b-system">
          <div className="system-label">
            📦 История сжата {msg.pending && <span className="caret" />}
          </div>
          {msg.text && <AssistantMarkdown text={msg.text} />}
        </div>
      </div>
    );
  }

  const streamingAssistant = !isUser && msg.pending;
  return (
    <div className={`row ${isUser ? "row-user" : "row-assistant"}`}>
      <div className={`avatar ${isUser ? "av-user" : "av-bot"}`}>
        {isUser ? "🧑" : "✨"}
      </div>
      <div className={`bubble ${isUser ? "b-user" : "b-bot"}`}>
        {isUser ? (
          // Юзер-сообщения оставляем plain-text: в них обычно нечего
          // форматировать, а pre-wrap из CSS сохранит переносы строк.
          msg.text || null
        ) : msg.text ? (
          <AssistantMarkdown text={msg.text} />
        ) : streamingAssistant ? (
          <ThinkingDots />
        ) : null}
        {streamingAssistant && msg.text && <span className="caret" />}
      </div>
    </div>
  );
}

// Мемоизируем по тексту — иначе на каждом стриминговом чанке заново парсится
// весь markdown-AST и подсвечивается каждый code-block в истории.
const AssistantMarkdown = memo(function AssistantMarkdown({
  text,
}: {
  text: string;
}) {
  return (
    <div className="md">
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        rehypePlugins={[rehypeHighlight]}
        components={{
          // Внешние ссылки открываем в новой вкладке.
          a: ({ node: _n, ...props }) => (
            <a {...props} target="_blank" rel="noopener noreferrer" />
          ),
        }}
      >
        {text}
      </ReactMarkdown>
    </div>
  );
});

function ThinkingDots() {
  // Появляется, пока ассистент ещё не прислал первый чанк.
  return (
    <span className="thinking" aria-label="ассистент печатает">
      <span /> <span /> <span />
    </span>
  );
}
