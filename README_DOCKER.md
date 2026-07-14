# Docker запуск

Эта версия запускает три сервиса:

- `db` — PostgreSQL;
- `bot` — Telegram-бот;
- `web` — FastAPI-веб-интерфейс для просмотра заданий и решений.

## Команды

```bash
cp .env.example .env
# заполните TELEGRAM_TOKEN и GEMINI_API_KEY

docker compose up --build
```

Веб-интерфейс: `http://localhost:8000`.

Если нужно перенести старые данные из `data/cases.json`:

```bash
docker compose exec bot python migrate_json_to_postgres.py
```
