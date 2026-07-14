import os
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import OperationalError


BASE_DIR = Path(__file__).resolve().parents[1]
load_dotenv(BASE_DIR / ".env", override=False)

DEFAULT_DATABASE_URL = "postgresql+psycopg://case_user:case_password@localhost:5432/case_db"
DATABASE_URL = os.getenv("DATABASE_URL", DEFAULT_DATABASE_URL)

engine: Engine = create_engine(
    DATABASE_URL,
    future=True,
    pool_pre_ping=True,
)


def _dt_to_iso(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.isoformat()
    return str(value)


def _case_row_to_dict(row: Any) -> dict[str, Any]:
    item = dict(row)
    item["timestamp"] = _dt_to_iso(item.pop("created_at", None))
    item["checked_at"] = _dt_to_iso(item.get("checked_at"))
    return item


def _settings_row_to_dict(row: Any) -> dict[str, Any]:
    item = dict(row)
    item["updated_at"] = _dt_to_iso(item.get("updated_at"))
    return item


def init_storage(retries: int = 30, delay: float = 2.0) -> None:
    """Create PostgreSQL tables. Retries are useful when Docker starts bot before DB is ready."""
    last_error: Exception | None = None

    for attempt in range(1, retries + 1):
        try:
            with engine.begin() as conn:
                conn.execute(text("CREATE EXTENSION IF NOT EXISTS pgcrypto"))
                conn.execute(text("""
                    CREATE TABLE IF NOT EXISTS cases (
                        id SERIAL PRIMARY KEY,
                        user_id BIGINT NOT NULL,
                        language VARCHAR(10) NOT NULL DEFAULT 'ru',
                        specialty TEXT NOT NULL,
                        level TEXT NOT NULL,
                        task_topic TEXT NOT NULL,
                        task_type TEXT,
                        case_text TEXT NOT NULL,
                        solution_text TEXT,
                        feedback_text TEXT,
                        solution_submitted BOOLEAN NOT NULL DEFAULT FALSE,
                        source_type TEXT NOT NULL DEFAULT 'message',
                        source_name TEXT,
                        source_text TEXT,
                        difficulty TEXT NOT NULL DEFAULT 'medium',
                        review_status TEXT NOT NULL DEFAULT 'unchecked',
                        hint_text TEXT,
                        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                        checked_at TIMESTAMPTZ
                    )
                """))
                conn.execute(text("""
                    CREATE TABLE IF NOT EXISTS user_settings (
                        user_id BIGINT PRIMARY KEY,
                        language VARCHAR(10),
                        specialty TEXT,
                        level TEXT,
                        task_type TEXT,
                        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                    )
                """))
                # Compatibility with old databases: add new columns safely and keep
                # old NOT NULL columns insertable after the project simplification.
                conn.execute(text("ALTER TABLE cases ALTER COLUMN specialty SET DEFAULT '-'"))
                conn.execute(text("ALTER TABLE cases ALTER COLUMN level SET DEFAULT '-'"))
                conn.execute(text("ALTER TABLE cases ALTER COLUMN task_topic SET DEFAULT 'Новый учебный кейс'"))
                conn.execute(text("ALTER TABLE cases ADD COLUMN IF NOT EXISTS source_type TEXT NOT NULL DEFAULT 'message'"))
                conn.execute(text("ALTER TABLE cases ADD COLUMN IF NOT EXISTS source_name TEXT"))
                conn.execute(text("ALTER TABLE cases ADD COLUMN IF NOT EXISTS source_text TEXT"))
                conn.execute(text("ALTER TABLE cases ADD COLUMN IF NOT EXISTS difficulty TEXT NOT NULL DEFAULT 'medium'"))
                conn.execute(text("ALTER TABLE cases ADD COLUMN IF NOT EXISTS review_status TEXT NOT NULL DEFAULT 'unchecked'"))
                conn.execute(text("ALTER TABLE cases ADD COLUMN IF NOT EXISTS hint_text TEXT"))
                conn.execute(text("CREATE INDEX IF NOT EXISTS idx_cases_user_id ON cases(user_id)"))
                conn.execute(text("CREATE INDEX IF NOT EXISTS idx_cases_created_at ON cases(created_at DESC)"))
            return
        except OperationalError as exc:
            last_error = exc
            if attempt == retries:
                break
            time.sleep(delay)

    raise RuntimeError(f"PostgreSQL is not available: {last_error}")


def save_case(
    user_id: int,
    language: str,
    direction: str,
    level: str,
    goal: str,
    case_text: str,
    task_type: str | None = None,
    source_type: str = "message",
    source_name: str | None = None,
    source_text: str | None = None,
    difficulty: str = "medium",
    review_status: str = "unchecked",
    hint_text: str | None = None,
) -> dict[str, Any]:
    with engine.begin() as conn:
        row = conn.execute(
            text("""
                INSERT INTO cases (
                    user_id, language, specialty, level, task_topic, task_type, case_text,
                    source_type, source_name, source_text, difficulty, review_status, hint_text
                )
                VALUES (
                    :user_id, :language, :specialty, :level, :task_topic, :task_type, :case_text,
                    :source_type, :source_name, :source_text, :difficulty, :review_status, :hint_text
                )
                RETURNING *
            """),
            {
                "user_id": user_id,
                "language": language,
                "specialty": direction,
                "level": level,
                "task_topic": goal,
                "task_type": task_type,
                "case_text": case_text,
                "source_type": source_type,
                "source_name": source_name,
                "source_text": source_text,
                "difficulty": difficulty,
                "review_status": review_status,
                "hint_text": hint_text,
            },
        ).mappings().one()
    return _case_row_to_dict(row)


def save_user_settings(
    user_id: int,
    language: str | None = None,
    specialty: str | None = None,
    level: str | None = None,
    task_type: str | None = None,
) -> None:
    with engine.begin() as conn:
        conn.execute(
            text("""
                INSERT INTO user_settings (user_id, language, specialty, level, task_type, updated_at)
                VALUES (:user_id, :language, :specialty, :level, :task_type, NOW())
                ON CONFLICT (user_id) DO UPDATE SET
                    language = COALESCE(EXCLUDED.language, user_settings.language),
                    specialty = COALESCE(EXCLUDED.specialty, user_settings.specialty),
                    level = COALESCE(EXCLUDED.level, user_settings.level),
                    task_type = COALESCE(EXCLUDED.task_type, user_settings.task_type),
                    updated_at = NOW()
            """),
            {
                "user_id": user_id,
                "language": language,
                "specialty": specialty,
                "level": level,
                "task_type": task_type,
            },
        )


def get_user_settings(user_id: int) -> dict[str, Any]:
    with engine.begin() as conn:
        row = conn.execute(
            text("SELECT * FROM user_settings WHERE user_id = :user_id"),
            {"user_id": user_id},
        ).mappings().first()
    return _settings_row_to_dict(row) if row else {}


def save_solution_feedback(
    user_id: int,
    case_text: str,
    solution_text: str,
    feedback_text: str,
) -> None:
    with engine.begin() as conn:
        conn.execute(
            text("""
                UPDATE cases
                SET
                    solution_text = :solution_text,
                    feedback_text = :feedback_text,
                    checked_at = NOW(),
                    solution_submitted = TRUE,
                    review_status = 'checked'
                WHERE id = (
                    SELECT id
                    FROM cases
                    WHERE user_id = :user_id AND case_text = :case_text
                    ORDER BY id DESC
                    LIMIT 1
                )
            """),
            {
                "user_id": user_id,
                "case_text": case_text,
                "solution_text": solution_text,
                "feedback_text": feedback_text,
            },
        )


def get_user_cases(user_id: int, limit: int = 10) -> list[dict[str, Any]]:
    with engine.begin() as conn:
        rows = conn.execute(
            text("""
                SELECT *
                FROM cases
                WHERE user_id = :user_id
                ORDER BY created_at DESC, id DESC
                LIMIT :limit
            """),
            {"user_id": user_id, "limit": limit},
        ).mappings().all()
    return [_case_row_to_dict(row) for row in rows]


def get_user_cases_by_source(user_id: int, source_kind: str, limit: int = 10) -> list[dict[str, Any]]:
    """Return cases separated by origin.

    generated = AI-generated cases only;
    manual = user's own cases, including files added as own cases.
    """
    if source_kind == "manual":
        condition = "source_type IN ('manual', 'own_file')"
    elif source_kind == "generated":
        condition = "source_type NOT IN ('manual', 'own_file')"
    else:
        condition = "TRUE"

    with engine.begin() as conn:
        rows = conn.execute(
            text(f"""
                SELECT *
                FROM cases
                WHERE user_id = :user_id
                  AND {condition}
                ORDER BY created_at DESC, id DESC
                LIMIT :limit
            """),
            {"user_id": user_id, "limit": limit},
        ).mappings().all()
    return [_case_row_to_dict(row) for row in rows]


def _case_review_status(item: dict[str, Any]) -> str:
    """Project uses only two statuses: checked / unchecked."""
    return "checked" if item.get("solution_submitted") or item.get("review_status") == "checked" else "unchecked"


def _case_matches_filters(
    item: dict[str, Any],
    status_filters: list[str] | None = None,
    task_type_filters: list[str] | None = None,
    level_filters: list[str] | None = None,
    difficulty_filters: list[str] | None = None,
) -> bool:
    status_filters = [value for value in (status_filters or []) if value and value != "all"]
    difficulty_filters = [value for value in (difficulty_filters or []) if value and value != "all"]

    if status_filters and _case_review_status(item) not in status_filters:
        return False
    if difficulty_filters and (item.get("difficulty") or "medium") not in difficulty_filters:
        return False
    return True

def get_user_cases_filtered(
    user_id: int,
    status_filters: list[str] | None = None,
    task_type_filters: list[str] | None = None,
    level_filters: list[str] | None = None,
    difficulty_filters: list[str] | None = None,
    source_kind: str | None = None,
    limit: int = 500,
) -> list[dict[str, Any]]:
    # source_kind нужен странице пользователя в localhost:
    # generated — только обычные ИИ-кейсы; manual — старые пользовательские кейсы, если они остались в БД.
    if source_kind in {"generated", "manual"}:
        items = get_user_cases_by_source(user_id=user_id, source_kind=source_kind, limit=limit)
    else:
        items = get_user_cases(user_id=user_id, limit=limit)

    return [
        item for item in items
        if _case_matches_filters(
            item,
            status_filters=status_filters,
            difficulty_filters=difficulty_filters,
        )
    ]

def get_users_summary(limit: int = 500) -> list[dict[str, Any]]:
    with engine.begin() as conn:
        rows = conn.execute(
            text("""
                WITH users AS (
                    SELECT user_id FROM cases
                    UNION
                    SELECT user_id FROM user_settings
                ),
                latest_cases AS (
                    SELECT DISTINCT ON (user_id)
                        user_id,
                        specialty,
                        level,
                        task_type,
                        created_at
                    FROM cases
                    ORDER BY user_id, created_at DESC, id DESC
                ),
                case_counts AS (
                    SELECT
                        user_id,
                        COUNT(*) AS total_cases,
                                        COUNT(*) FILTER (WHERE review_status = 'checked' OR solution_submitted = TRUE) AS checked_cases,
                        COUNT(*) FILTER (WHERE COALESCE(review_status, 'unchecked') <> 'checked' AND solution_submitted = FALSE) AS unchecked_cases,
                        MAX(created_at) AS last_created_at
                    FROM cases
                    GROUP BY user_id
                )
                SELECT
                    users.user_id,
                    COALESCE(user_settings.specialty, latest_cases.specialty, '-') AS specialty,
                    COALESCE(user_settings.level, latest_cases.level, '-') AS level,
                    COALESCE(user_settings.task_type, latest_cases.task_type, '-') AS task_type,
                    COALESCE(case_counts.total_cases, 0) AS total_cases,
                    COALESCE(case_counts.checked_cases, 0) AS checked_cases,
                    COALESCE(case_counts.unchecked_cases, 0) AS unchecked_cases,
                    case_counts.last_created_at
                FROM users
                LEFT JOIN user_settings ON user_settings.user_id = users.user_id
                LEFT JOIN latest_cases ON latest_cases.user_id = users.user_id
                LEFT JOIN case_counts ON case_counts.user_id = users.user_id
                ORDER BY case_counts.last_created_at DESC NULLS LAST, users.user_id DESC
                LIMIT :limit
            """),
            {"limit": limit},
        ).mappings().all()

    result = []
    for row in rows:
        item = dict(row)
        item["last_created_at"] = _dt_to_iso(item.get("last_created_at"))
        result.append(item)
    return result


def get_case_by_id(case_id: int) -> dict[str, Any] | None:
    with engine.begin() as conn:
        row = conn.execute(
            text("SELECT * FROM cases WHERE id = :case_id"),
            {"case_id": case_id},
        ).mappings().first()
    return _case_row_to_dict(row) if row else None


def get_user_case_by_id(user_id: int, case_id: int) -> dict[str, Any] | None:
    item = get_case_by_id(case_id)
    if item and item.get("user_id") == user_id:
        return item
    return None


def get_all_cases(limit: int = 50) -> list[dict[str, Any]]:
    """Main localhost history shows generated cases only."""
    with engine.begin() as conn:
        rows = conn.execute(
            text("""
                SELECT *
                FROM cases
                WHERE source_type NOT IN ('manual', 'own_file')
                ORDER BY created_at DESC, id DESC
                LIMIT :limit
            """),
            {"limit": limit},
        ).mappings().all()
    return [_case_row_to_dict(row) for row in rows]


def get_all_manual_cases(limit: int = 50) -> list[dict[str, Any]]:
    with engine.begin() as conn:
        rows = conn.execute(
            text("""
                SELECT *
                FROM cases
                WHERE source_type IN ('manual', 'own_file')
                ORDER BY created_at DESC, id DESC
                LIMIT :limit
            """),
            {"limit": limit},
        ).mappings().all()
    return [_case_row_to_dict(row) for row in rows]


def get_case_stats() -> dict[str, Any]:
    with engine.begin() as conn:
        row = conn.execute(text("""
            SELECT
                COUNT(*) AS total_cases,
                COUNT(*) FILTER (WHERE source_type NOT IN ('manual', 'own_file')) AS generated_cases,
                COUNT(*) FILTER (WHERE source_type IN ('manual', 'own_file')) AS manual_cases,
                COUNT(*) FILTER (WHERE review_status = 'checked' OR solution_submitted = TRUE) AS checked_solutions,
                COUNT(*) FILTER (WHERE COALESCE(review_status, 'unchecked') <> 'checked' AND solution_submitted = FALSE) AS unchecked_cases,
                COUNT(DISTINCT user_id) AS total_users
            FROM cases
        """)).mappings().one()
    return dict(row)

def delete_all_cases() -> int:
    """Delete all generated/manual cases and return deleted count."""
    with engine.begin() as conn:
        count = conn.execute(text("SELECT COUNT(*) FROM cases")).scalar_one()
        conn.execute(text("DELETE FROM cases"))
        conn.execute(text("ALTER SEQUENCE cases_id_seq RESTART WITH 1"))
    return int(count or 0)


def update_case_status(case_id: int, status: str, user_id: int | None = None) -> bool:
    if status not in {"unchecked", "checked"}:
        status = "unchecked"
    with engine.begin() as conn:
        result = conn.execute(
            text("""
                UPDATE cases
                SET review_status = :status,
                    solution_submitted = CASE WHEN :status = 'checked' THEN TRUE ELSE FALSE END,
                    checked_at = CASE WHEN :status = 'checked' THEN NOW() ELSE NULL END
                WHERE id = :case_id
                  AND (:user_id IS NULL OR user_id = :user_id)
            """),
            {"case_id": case_id, "status": status, "user_id": user_id},
        )
    return result.rowcount > 0

def get_user_progress(user_id: int) -> dict[str, Any]:
    with engine.begin() as conn:
        row = conn.execute(text("""
            SELECT
                COUNT(*) AS total_cases,
                COUNT(*) FILTER (WHERE source_type = 'manual') AS manual_cases,
                COUNT(*) FILTER (WHERE source_type <> 'manual') AS generated_cases,
                COUNT(*) FILTER (WHERE review_status = 'checked' OR solution_submitted = TRUE) AS checked_cases,
                COUNT(*) FILTER (WHERE COALESCE(review_status, 'unchecked') <> 'checked' AND solution_submitted = FALSE) AS unchecked_cases,
                MAX(created_at) AS last_created_at
            FROM cases
            WHERE user_id = :user_id
        """), {"user_id": user_id}).mappings().one()
    item = dict(row)
    item["last_created_at"] = _dt_to_iso(item.get("last_created_at"))
    return item

def import_legacy_case(record: dict[str, Any]) -> None:
    """Import one record from the old JSON storage without duplicating existing IDs."""
    created_at = record.get("timestamp")
    if not created_at:
        created_at = datetime.now(timezone.utc).isoformat()

    with engine.begin() as conn:
        conn.execute(
            text("""
                INSERT INTO cases (
                    id, user_id, language, specialty, level, task_topic, task_type,
                    case_text, solution_text, feedback_text, solution_submitted,
                    created_at, checked_at
                )
                VALUES (
                    :id, :user_id, :language, :specialty, :level, :task_topic, :task_type,
                    :case_text, :solution_text, :feedback_text, :solution_submitted,
                    :created_at, :checked_at
                )
                ON CONFLICT (id) DO NOTHING
            """),
            {
                "id": record.get("id"),
                "user_id": record.get("user_id"),
                "language": record.get("language") or "ru",
                "specialty": record.get("specialty") or record.get("direction") or "-",
                "level": record.get("level") or "-",
                "task_topic": record.get("task_topic") or record.get("goal") or "-",
                "task_type": record.get("task_type"),
                "case_text": record.get("case_text") or "",
                "solution_text": record.get("solution_text"),
                "feedback_text": record.get("feedback_text"),
                "solution_submitted": bool(record.get("solution_submitted")),
                "created_at": created_at,
                "checked_at": record.get("checked_at"),
            },
        )
        conn.execute(text("""
            SELECT setval(
                pg_get_serial_sequence('cases', 'id'),
                COALESCE((SELECT MAX(id) FROM cases), 1),
                TRUE
            )
        """))


def import_legacy_user_settings(user_id: int, settings: dict[str, Any]) -> None:
    save_user_settings(
        user_id=user_id,
        language=settings.get("language"),
        specialty=settings.get("specialty"),
        level=settings.get("level"),
        task_type=settings.get("task_type"),
    )
