# AI Chat

Fullstack-чат с поддержкой нескольких LLM-провайдеров, семантическим поиском по истории и стриминговыми ответами.

![demo](video.gif)

---

## Стек

| Слой       | Технологии                                                     |
| ---------- | -------------------------------------------------------------- |
| Backend    | FastAPI, SQLAlchemy (async), PostgreSQL + pgvector, Alembic    |
| LLM        | GROQ, Google Gemini (добавляются через API-ключи в настройках) |
| Embeddings | `intfloat/multilingual-e5-large` (HuggingFace, локально)       |
| Frontend   | React 18, TypeScript, Vite, react-markdown                     |

---

## Структура

```
fastApiProject/
├── backend/
│   ├── app/
│   │   ├── api/v1/       # роуты: auth, chats, settings
│   │   ├── repository/   # слой БД
│   │   ├── schemas/      # Pydantic-схемы
│   │   └── service/      # бизнес-логика
│   ├── core/             # security, embedding
│   ├── llm/              # клиенты GROQ и Gemini
│   ├── migrations/       # Alembic
│   ├── models/           # SQLAlchemy ORM
│   ├── config.py
│   └── main.py
└── frontend/
    └── src/
        ├── App.tsx
        ├── AuthScreen.tsx
        ├── ChatScreen.tsx
        └── SettingsModal.tsx
```

---

## Быстрый старт

### 1. Backend

```bash
cd backend
python -m venv venv
venv\Scripts\activate       # Windows
# source venv/bin/activate  # Linux/Mac

pip install -r requirements.txt
```

Создай файл `backend/.env`:

```env
DATABASE_URL=postgresql+asyncpg://user:password@localhost:5432/chatdb

JWT_SECRET_KEY=your-secret-key-here
JWT_ACCESS_TOKEN_EXPIRES=604800   # 7 дней в секундах (опционально)

# Опционально — глобальные ключи по умолчанию.
# Каждый пользователь может задать свои ключи через настройки в интерфейсе.
GEMINI_API_KEY=
GROQ_API_KEY=

# Папка для кэша HuggingFace-моделей (опционально)
HF_HOME=D:/hf_cache

# Размер embedding-модели (опционально, дефолт — multilingual-e5-large / 1024d)
EMBEDDING_MODEL_NAME=intfloat/multilingual-e5-large
EMBEDDING_DIM=1024
```

Применить миграции и запустить:

```bash
cd backend
alembic upgrade head
uvicorn main:app --reload --port 8765
```

API доступен на `http://localhost:8765`. Документация — `http://localhost:8765/docs`.

---

### 2. Frontend

```bash
cd frontend
npm install
npm run dev
```

Открыть `http://localhost:5173`.

---

## Возможности

- **Регистрация / вход** — JWT-аутентификация
- **Чаты** — создание, переименование, удаление
- **Стриминг** — ответы ассистента в реальном времени через SSE
- **Выбор модели** — любой провайдер и модель прямо в интерфейсе
- **Настройки** — каждый пользователь добавляет свои GROQ / Gemini API-ключи
- **Семантический поиск** — поиск по истории сообщений через pgvector
- **/compact** — сжатие длинной истории в краткое резюме
- **Markdown** — рендеринг ответов с подсветкой кода

---

## Переменные окружения (шпаргалка)

| Переменная             | Обязательно | Описание                                          |
| ---------------------- | :---------: | ------------------------------------------------- |
| `DATABASE_URL`         |     Да      | asyncpg URL к PostgreSQL                          |
| `JWT_SECRET_KEY`       |     Да      | Секрет для подписи токенов                        |
| `GROQ_API_KEY`         |     Нет     | Глобальный ключ GROQ                              |
| `GEMINI_API_KEY`       |     Нет     | Глобальный ключ Google Gemini                     |
| `HF_HOME`              |     Нет     | Путь для кэша моделей HuggingFace                 |
| `EMBEDDING_MODEL_NAME` |     Нет     | HF-модель для эмбеддингов                         |
| `EMBEDDING_DIM`        |     Нет     | Размерность векторов (должна совпадать с моделью) |
