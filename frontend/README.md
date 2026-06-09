# Frontend — FastAPI Chat

Минимальный React + TypeScript SPA для бекенда из `../backend`.

## Что внутри

- Vite + React 18 + TS, без сторонних UI-библиотек (всё на чистом CSS).
- Экран **логин / регистрация** с переключением.
- Список чатов слева, окно сообщений справа.
- **Стриминг ответа ассистента** через SSE: POST `/chats/{id}/stream`,
  читаем `ReadableStream` руками (EventSource не годится — он не умеет
  заголовки `Authorization` и метод POST).
- Анимации: появление сообщений (fade + lift), мигающий курсор-каретка
  в конце стримящегося ответа, прыгающие точки до первого чанка,
  градиентный aurora-фон на странице входа.

## Запуск (dev)

```powershell
# 1. Бекенд (в отдельном окне)
cd ..\backend
$env:DATABASE_URL = "postgresql+asyncpg://postgres:postgres@localhost:5432/postgres"
$env:JWT_SECRET_KEY = "change-me"
..\venv\Scripts\python.exe -m uvicorn main:app --port 8765 --reload

# 2. Фронт
cd ..\frontend
npm run dev
```

Открыть http://localhost:5173.

Vite-прокси (см. `vite.config.ts`) пробрасывает `/auth/*` и `/chats/*` на
`http://127.0.0.1:8765`, поэтому фронт работает без CORS-вопросов.
Чтобы указать другой адрес бекенда: `VITE_API_TARGET=http://host:port npm run dev`.

## Сборка

```powershell
npm run build      # → dist/
npm run preview    # локальный просмотр сборки
```

## Структура

```
src/
  main.tsx          точка входа
  App.tsx           роутинг auth ↔ chat по наличию токена
  AuthScreen.tsx    форма login / register
  ChatScreen.tsx    сайдбар + сообщения + composer + стрим
  api.ts            HTTP-клиент, парсинг SSE через fetch
  types.ts          зеркало pydantic-схем бекенда
  styles.css        тёмная тема + keyframes
```
