from __future__ import annotations

from pathlib import Path
import re

from datetime import datetime, timezone

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from modules.database import (
    delete_all_cases,
    get_all_cases,
    get_case_by_id,
    get_case_stats,
    get_user_cases_filtered,
    get_users_summary,
    init_storage,
    update_case_status,
)
from modules.utils import create_case_docx, create_case_pdf, format_datetime_local


BASE_DIR = Path(__file__).resolve().parent

app = FastAPI(
    title="Diploma Case Bot Web",
    description="Web interface for generated educational cases and checked solutions.",
    version="1.0.0",
)

app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))


def short_text(value: str | None, length: int = 180) -> str:
    if not value:
        return ""
    text = " ".join(value.split())
    return text if len(text) <= length else text[:length].rstrip() + "…"


def pretty_date(value: str | None) -> str:
    return format_datetime_local(value)


GENERIC_CASE_TITLES = {"", "-", "учебный кейс", "кейс", "learning case", "case"}


def case_title(case: dict | None) -> str:
    if not case:
        return "Кейс"

    topic = " ".join(str(case.get("task_topic") or "").split()).strip()
    if topic and topic.casefold() not in GENERIC_CASE_TITLES:
        return topic

    case_text = case.get("case_text") or ""
    lines = [line.strip() for line in case_text.splitlines() if line.strip()]

    for index, line in enumerate(lines[:12]):
        cleaned = line.strip().strip(' "«»“”`*_')
        cleaned = cleaned.lstrip("#*•-–— ").strip()
        cleaned = re.sub(r"^(?:\d+[.)]\s*)?", "", cleaned).strip()
        cleaned = cleaned.strip(' "«»“”`*_')
        cleaned = re.sub(
            r"^(название(?:\s+кейса|\s+задания)?|тема(?:\s+кейса|\s+задания)?|case\s+title|title|кейстің\s+атауы|атауы)\s*[:：\-–—]*\s*",
            "",
            cleaned,
            flags=re.IGNORECASE,
        ).strip(' "«»“”`*_:：-–—')
        if cleaned and cleaned.casefold() not in GENERIC_CASE_TITLES:
            if cleaned.casefold() in {"название кейса", "название задания", "case title", "title", "кейстің атауы", "атауы"}:
                if index + 1 < len(lines):
                    continue
            return cleaned[:120]

    return f"Кейс #{case.get('id', '')}".strip()




def difficulty_label(value: str | None) -> str:
    return {"easy": "Лёгкий", "medium": "Средний", "hard": "Сложный"}.get(value or "medium", "Средний")


def source_label(case: dict | None) -> str:
    if not case:
        return "—"
    if case.get("source_type") in {"file", "own_file"}:
        return f"Файл: {case.get('source_name') or 'без имени'}"
    if case.get("source_type") == "manual":
        return "Добавлен вручную"
    return "Сообщение пользователя"


def review_status_label(value: str | None) -> str:
    return "Проверен" if value == "checked" else "Не проверен"

templates.env.filters["short_text"] = short_text
templates.env.filters["pretty_date"] = pretty_date
templates.env.filters["case_title"] = case_title
templates.env.filters["difficulty_label"] = difficulty_label
templates.env.filters["source_label"] = source_label
templates.env.filters["review_status_label"] = review_status_label


@app.on_event("startup")
def startup() -> None:
    init_storage()


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/", response_class=HTMLResponse)
def index(request: Request) -> HTMLResponse:
    # Главная история localhost показывает только обычные кейсы, сгенерированные ИИ.
    cases = get_all_cases(limit=100)
    stats = get_case_stats()
    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={
            "title": "Учебные задания",
            "cases": cases,
            "stats": stats,
        },
    )


@app.get("/users", response_class=HTMLResponse)
def users_page(request: Request) -> HTMLResponse:
    users = get_users_summary(limit=500)
    return templates.TemplateResponse(
        request=request,
        name="users.html",
        context={
            "title": "Пользователи",
            "users": users,
        },
    )


@app.get("/users/{user_id}", response_class=HTMLResponse)
def user_page(user_id: int, request: Request) -> HTMLResponse:
    status_values = request.query_params.getlist("status")
    allowed_statuses = {"all", "checked", "unchecked"}
    selected_status = "all"
    for value in reversed(status_values):
        if value in allowed_statuses:
            selected_status = value
            break

    difficulty_values = [
        value for value in request.query_params.getlist("difficulty")
        if value in {"all", "easy", "medium", "hard"}
    ]

    # В профиле можно выбрать максимум 2 сложности одновременно.
    # Если выбраны все 3 уровня, это то же самое, что «Все уровни».
    if not difficulty_values or "all" in difficulty_values:
        selected_difficulties = ["all"]
    else:
        unique_difficulties = []
        for value in difficulty_values:
            if value not in unique_difficulties:
                unique_difficulties.append(value)
        selected_difficulties = ["all"] if len(unique_difficulties) >= 3 else unique_difficulties[:2]

    cases = get_user_cases_filtered(
        user_id=user_id,
        status_filters=[selected_status],
        difficulty_filters=selected_difficulties,
        source_kind="generated",
        limit=500,
    )

    all_cases = get_user_cases_filtered(
        user_id=user_id,
        source_kind="generated",
        limit=500,
    )
    checked_count = sum(1 for item in all_cases if item.get("solution_submitted") or item.get("review_status") == "checked")
    unchecked_count = len(all_cases) - checked_count

    return templates.TemplateResponse(
        request=request,
        name="user_cases.html",
        context={
            "title": f"Задания пользователя {user_id}",
            "user_id": user_id,
            "cases": cases,
            "total_count": len(all_cases),
            "checked_count": checked_count,
            "unchecked_count": unchecked_count,
            "selected_status": selected_status,
            "selected_difficulties": selected_difficulties,
        },
    )


@app.get("/cases/{case_id}", response_class=HTMLResponse)
def case_detail(case_id: int, request: Request) -> HTMLResponse:
    case = get_case_by_id(case_id)
    if not case:
        raise HTTPException(status_code=404, detail="Case not found")
    return templates.TemplateResponse(
        request=request,
        name="case_detail.html",
        context={
            "title": f"Задание #{case_id}",
            "case": case,
        },
    )




@app.get("/history/clear", response_class=HTMLResponse)
def clear_history_page(request: Request) -> HTMLResponse:
    stats = get_case_stats()
    return templates.TemplateResponse(
        request=request,
        name="clear_history.html",
        context={"title": "Удалить историю кейсов", "stats": stats},
    )


@app.post("/history/clear")
def clear_history_confirm() -> RedirectResponse:
    delete_all_cases()
    return RedirectResponse(url="/", status_code=303)


@app.post("/cases/{case_id}/status")
async def change_case_status(case_id: int, request: Request) -> RedirectResponse:
    form = await request.form()
    status = str(form.get("review_status") or "unchecked")
    update_case_status(case_id, status)
    return RedirectResponse(url=f"/cases/{case_id}", status_code=303)


@app.get("/cases/{case_id}/pdf")
def case_pdf(case_id: int) -> FileResponse:
    case = get_case_by_id(case_id)
    if not case:
        raise HTTPException(status_code=404, detail="Case not found")

    tmp_dir = BASE_DIR / "tmp"
    tmp_dir.mkdir(exist_ok=True)

    safe_title = re.sub(r"[\\/:*?\"<>|]+", " ", case_title(case))
    safe_title = re.sub(r"\s+", "_", safe_title).strip("._- ") or f"case_{case_id}"
    path = tmp_dir / f"{safe_title[:80]}.pdf"

    create_case_pdf(
        str(path),
        case.get("case_text") or "",
        metadata={
            "topic": case_title(case),
            "generated_at": format_datetime_local(case.get("timestamp") or datetime.now(timezone.utc)),
            "difficulty": difficulty_label(case.get("difficulty")),
            "source": source_label(case),
        },
        language=case.get("language") or "ru",
    )

    return FileResponse(path, filename=path.name, media_type="application/pdf")


@app.get("/cases/{case_id}/word")
def case_word(case_id: int) -> FileResponse:
    case = get_case_by_id(case_id)
    if not case:
        raise HTTPException(status_code=404, detail="Case not found")
    tmp_dir = BASE_DIR / "tmp"
    tmp_dir.mkdir(exist_ok=True)
    safe_title = re.sub(r"[\\/:*?\"<>|]+", " ", case_title(case))
    safe_title = re.sub(r"\s+", "_", safe_title).strip("._- ") or f"case_{case_id}"
    path = tmp_dir / f"{safe_title[:80]}.docx"
    create_case_docx(
        str(path),
        case.get("case_text") or "",
        metadata={
            "topic": case_title(case),
            "generated_at": format_datetime_local(case.get("timestamp") or datetime.now(timezone.utc)),
            "difficulty": difficulty_label(case.get("difficulty")),
            "source": source_label(case),
        },
        language=case.get("language") or "ru",
    )
    return FileResponse(path, filename=path.name, media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document")

@app.get("/api/cases/{case_id}")
def case_api(case_id: int) -> dict:
    case = get_case_by_id(case_id)
    if not case:
        raise HTTPException(status_code=404, detail="Case not found")
    return case
