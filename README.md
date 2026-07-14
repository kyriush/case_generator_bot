# Diploma Case Bot

Telegram-бот для генерации учебных кейсов с помощью Gemini, проверки решений студентов и просмотра истории через FastAPI-веб-интерфейс. Данные хранятся в PostgreSQL.

## Что внутри

- `main.py` - Telegram-бот.
- `web.py` - FastAPI-веб-интерфейс.
- `modules/database.py` - работа с PostgreSQL через SQLAlchemy.
- `modules/ai_handler.py` - интеграция с Gemini.
- `templates/` и `static/` - страницы и стили веб-интерфейса.
- `docker-compose.yml` - запуск PostgreSQL, бота и веб-интерфейса.

## Быстрый запуск через Docker

1. Создайте файл окружения:

```bash
cp .env.example .env
```

2. Заполните в `.env` значения:

```env
TELEGRAM_TOKEN=your_telegram_bot_token
GEMINI_API_KEY=your_gemini_api_key
POSTGRES_PASSWORD=your_local_password
```

3. Запустите проект:

```bash
docker compose up --build
```

После запуска:

- Telegram-бот работает через long polling.
- Веб-интерфейс доступен на `http://localhost:8000`.
- PostgreSQL доступен на `localhost:5432`.

## Запуск без Docker

Нужен установленный PostgreSQL и Python 3.13 или совместимая версия Python 3.

```bash
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env
```

Заполните `.env`, создайте базу данных PostgreSQL и проверьте `DATABASE_URL`.

Запуск бота:

```bash
python main.py
```

Запуск веб-интерфейса во втором терминале:

```bash
uvicorn web:app --reload --host 127.0.0.1 --port 8000
```

## Перенос старых JSON-данных

Если у вас есть локальный файл `data/cases.json`, после запуска PostgreSQL можно импортировать его:

```bash
docker compose exec bot python migrate_json_to_postgres.py
```

или без Docker:

```bash
python migrate_json_to_postgres.py
```

## Что не публиковать на GitHub

В репозиторий не должны попадать:

- `.env` и любые реальные токены;
- `data/cases.json`, потому что там могут быть Telegram user_id, решения и история пользователей;
- `logs/`, потому что в логах могут быть user_id и служебные данные;
- `tmp/`, потому что там создаются временные PDF/DOCX-файлы.

Эти пути уже добавлены в `.gitignore` и `.dockerignore`, но при ручной загрузке через браузер проверьте, что не добавляете их случайно.

## Подготовка к публикации

```bash
git init
git add .
git status
git commit -m "Initial public version"
git branch -M main
git remote add origin https://github.com/<user>/<repo>.git
git push -u origin main
```

Перед коммитом убедитесь, что в `git status` нет `.env`, `data/cases.json`, `logs/bot.log` и файлов из `tmp/`.

Если эти файлы уже были добавлены в git до появления `.gitignore`, снимите их с отслеживания, не удаляя локальные копии:

```bash
git rm --cached .env
git rm --cached data/cases.json
git rm --cached logs/bot.log
git rm --cached -r tmp
git commit -m "Remove local runtime files from repository"
```
