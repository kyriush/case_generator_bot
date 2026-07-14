# Diploma Case Bot: Telegram + FastAPI + PostgreSQL

В этой версии Django не используется. Вместо него добавлен лёгкий веб-интерфейс на **FastAPI**, а история заданий, решений и отзывов ИИ хранится в **PostgreSQL**.

## Что входит

- `main.py` — Telegram-бот.
- `web.py` — веб-интерфейс FastAPI.
- `modules/database.py` — работа с PostgreSQL через SQLAlchemy.
- `templates/` — HTML-шаблоны страниц.
- `static/style.css` — стили веб-интерфейса.
- `migrate_json_to_postgres.py` — перенос старой истории из `data/cases.json` в PostgreSQL.
- `docker-compose.yml` — запуск PostgreSQL, Telegram-бота и веб-интерфейса.

## Запуск через Docker

1. Создайте файл `.env` на основе `.env.example`:

```bash
cp .env.example .env
```

2. Заполните в `.env`:

```env
TELEGRAM_TOKEN=ваш_telegram_token
GEMINI_API_KEY=ваш_gemini_api_key
GEMINI_MODEL=gemini-3-flash-preview
```

3. Запустите проект:

```bash
docker compose up --build
```

После запуска:

- Telegram-бот работает через long polling.
- Веб-интерфейс доступен по адресу `http://localhost:8000`.
- PostgreSQL доступен на `localhost:5432`.

## Перенос старых данных из JSON

Если в папке `data/` есть старый файл `cases.json`, после первого запуска контейнеров выполните:

```bash
docker compose exec bot python migrate_json_to_postgres.py
```

Скрипт перенесёт:

- сгенерированные задания;
- решения студентов;
- отзывы ИИ;
- сохранённые настройки пользователей.

## Страницы веб-интерфейса

- `/` — все последние задания.
- `/cases/{id}` — страница одного задания, решения и проверки.
- `/users/{user_id}` — история конкретного пользователя.
- `/api/cases/{id}` — JSON одного задания.
- `/health` — проверка работы веб-приложения.

## Запуск без Docker

Нужен установленный PostgreSQL.

1. Установите зависимости:

```bash
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
```

2. Создайте БД `case_db` и пользователя `case_user` или измените `DATABASE_URL` в `.env`.

3. Запустите бота:

```bash
python main.py
```

4. Во втором терминале запустите веб-интерфейс:

```bash
uvicorn web:app --reload --host 127.0.0.1 --port 8000
```
