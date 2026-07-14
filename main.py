import logging
import os
import re
from datetime import datetime, timezone
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
ENV_PATH = BASE_DIR / ".env"
load_dotenv(ENV_PATH, override=True)

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, ReplyKeyboardMarkup, ReplyKeyboardRemove
from telegram.constants import ChatAction
from telegram.error import TimedOut, NetworkError
from telegram.request import HTTPXRequest
from telegram.ext import (
    Application,
    ApplicationBuilder,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    ConversationHandler,
    MessageHandler,
    filters,
)

from modules.ai_handler import AIServiceError, evaluate_solution, generate_case
from modules.database import (
    get_user_case_by_id,
    get_case_by_id,
    get_user_cases,
    get_user_cases_by_source,
    get_user_settings,
    get_user_progress,
    init_storage,
    save_case,
    save_solution_feedback,
    save_user_settings,
)
from modules.utils import create_case_docx, create_case_pdf, format_datetime_local, t

TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN")
if not TELEGRAM_TOKEN:
    raise RuntimeError("TELEGRAM_TOKEN is not set in .env")

MAX_INPUT_TEXT_LEN = 12000
MAX_TOPIC_LEN = 180
CASE_DIFFICULTY, CASE_INPUT, SOLUTION = range(3)

SUPPORTED_TEXT_FILE_EXTENSIONS = {
    ".txt", ".py", ".md", ".json", ".csv", ".log", ".ini",
    ".yaml", ".yml", ".js", ".java", ".cpp", ".c", ".html", ".css",
    ".sql", ".xml", ".ts", ".jsx", ".tsx", ".php", ".rb", ".go", ".rs"
}
SUPPORTED_DOCUMENT_EXTENSIONS = SUPPORTED_TEXT_FILE_EXTENSIONS | {".pdf", ".docx"}


def setup_logging() -> None:
    Path("logs").mkdir(exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
        handlers=[
            logging.FileHandler("logs/bot.log", encoding="utf-8"),
            logging.StreamHandler(),
        ],
    )
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("telegram").setLevel(logging.WARNING)


logger = logging.getLogger(__name__)


def get_lang(context: ContextTypes.DEFAULT_TYPE) -> str:
    lang = context.user_data.get("lang", "ru")
    return lang if lang in ("ru", "en", "kk") else "ru"


def clean_ai_text(text: str) -> str:
    if not text:
        return ""
    text = text.replace("**", "")
    text = re.sub(r"^\s*#{1,6}\s*", "", text, flags=re.MULTILINE)
    return text.strip()


def main_menu_keyboard(lang: str) -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        [
            [t(lang, "btn_generate")],
            [t(lang, "btn_history"), t(lang, "btn_progress")],
            [t(lang, "btn_change_language"), t(lang, "btn_help")],
        ],
        resize_keyboard=True,
    )


def difficulty_keyboard(lang: str) -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        [
            [t(lang, "difficulty_easy"), t(lang, "difficulty_medium"), t(lang, "difficulty_hard")],
            [t(lang, "btn_main_menu")],
        ],
        resize_keyboard=True,
    )


def case_actions_keyboard(lang: str) -> ReplyKeyboardMarkup:
    # Кнопки разнесены по строкам, чтобы в Telegram они не были скучены.
    # Исходный материал убран из Telegram-меню.
    return ReplyKeyboardMarkup(
        [
            [t(lang, "btn_check_solution"), t(lang, "btn_show_hint")],
            [t(lang, "btn_generate_new")],
            [t(lang, "btn_share_case")],
            [t(lang, "btn_save_pdf")],
            [t(lang, "btn_save_word")],
            [t(lang, "btn_history"), t(lang, "btn_progress")],
            [t(lang, "btn_main_menu")],
        ],
        resize_keyboard=True,
    )


def solution_actions_keyboard(lang: str) -> ReplyKeyboardMarkup:
    # После проверки решения кнопки тоже не скучены.
    # Исходный материал убран из Telegram-меню.
    return ReplyKeyboardMarkup(
        [
            [t(lang, "btn_send_another_solution"), t(lang, "btn_show_hint")],
            [t(lang, "btn_generate_new")],
            [t(lang, "btn_share_case")],
            [t(lang, "btn_save_pdf")],
            [t(lang, "btn_save_word")],
            [t(lang, "btn_history"), t(lang, "btn_progress")],
            [t(lang, "btn_main_menu")],
        ],
        resize_keyboard=True,
    )


def progress_keyboard(lang: str) -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        [
            [t(lang, "btn_main_menu")],
            [t(lang, "btn_generate")],
            [t(lang, "btn_history")],
        ],
        resize_keyboard=True,
    )



def difficulty_code(lang: str, label: str) -> str | None:
    mapping = {
        t(lang, "difficulty_easy"): "easy",
        t(lang, "difficulty_medium"): "medium",
        t(lang, "difficulty_hard"): "hard",
        "Лёгкий": "easy", "Легкий": "easy", "Easy": "easy", "Жеңіл": "easy",
        "Средний": "medium", "Medium": "medium", "Орта": "medium",
        "Сложный": "hard", "Hard": "hard", "Күрделі": "hard",
    }
    return mapping.get(label.strip())


def difficulty_label(lang: str, code: str | None) -> str:
    if code == "easy":
        return t(lang, "difficulty_easy")
    if code == "hard":
        return t(lang, "difficulty_hard")
    return t(lang, "difficulty_medium")


def review_status_label(case: dict) -> str:
    return "Проверен" if case.get("solution_submitted") or case.get("review_status") == "checked" else "Не проверен"


async def show_main_menu(chat_id: int, context: ContextTypes.DEFAULT_TYPE, lang: str, text: str | None = None) -> None:
    await context.bot.send_message(chat_id=chat_id, text=text or t(lang, "menu_title"), reply_markup=main_menu_keyboard(lang))


async def send_long_message(chat_id: int, context: ContextTypes.DEFAULT_TYPE, text: str):
    max_len = 4000
    if len(text) <= max_len:
        await context.bot.send_message(chat_id, text)
        return

    parts: list[str] = []
    current = ""
    for p in text.split("\n\n"):
        if len(current) + len(p) + 2 <= max_len:
            current += ("\n\n" if current else "") + p
        else:
            if current:
                parts.append(current)
            current = p
    if current:
        parts.append(current)

    for part in parts:
        await context.bot.send_message(chat_id, part)


async def _download_document(document) -> tuple[Path, str, str]:
    file_name = document.file_name or "uploaded_file"
    suffix = Path(file_name).suffix.lower()
    if suffix not in SUPPORTED_DOCUMENT_EXTENSIONS:
        raise ValueError("unsupported_file")

    tg_file = await document.get_file()
    tmp_dir = Path("tmp")
    tmp_dir.mkdir(exist_ok=True)
    safe_name = re.sub(r"[^\w.()\- а-яА-ЯёЁқҚәӘіІңҢғҒүҮұҰһҺөӨ]+", "_", file_name)
    local_path = tmp_dir / safe_name
    await tg_file.download_to_drive(custom_path=str(local_path))
    return local_path, file_name, suffix


def _read_text_file(local_path: Path) -> str:
    for encoding in ("utf-8", "utf-8-sig", "cp1251", "latin-1"):
        try:
            return local_path.read_text(encoding=encoding)
        except UnicodeDecodeError:
            continue
    return local_path.read_text(encoding="latin-1", errors="ignore")


def _read_pdf_file(local_path: Path) -> str:
    try:
        from pypdf import PdfReader
    except ImportError as exc:
        raise ValueError("pdf_dependency_missing") from exc

    reader = PdfReader(str(local_path))
    pages = []
    for page in reader.pages[:20]:
        pages.append(page.extract_text() or "")
    return "\n\n".join(pages).strip()


def _read_docx_file(local_path: Path) -> str:
    try:
        from docx import Document
    except ImportError as exc:
        raise ValueError("docx_dependency_missing") from exc

    doc = Document(str(local_path))
    return "\n".join(p.text for p in doc.paragraphs if p.text.strip()).strip()


async def read_uploaded_document_text(document) -> str:
    local_path, file_name, suffix = await _download_document(document)

    if suffix == ".pdf":
        content = _read_pdf_file(local_path)
    elif suffix == ".docx":
        content = _read_docx_file(local_path)
    else:
        content = _read_text_file(local_path)

    content = (content or "").strip()
    if not content:
        raise ValueError("empty_file")

    if len(content) > MAX_INPUT_TEXT_LEN:
        content = content[:MAX_INPUT_TEXT_LEN] + "\n\n[truncated]"

    return f"Файл: {file_name}\n\n{content}"


GENERIC_CASE_TITLES = {"", "-", "учебный кейс", "кейс", "learning case", "case"}


def _clean_case_title(value: str | None) -> str:
    title = re.sub(r"\s+", " ", value or "").strip()
    title = re.sub(r"^#{1,6}\s*", "", title).strip()
    title = re.sub(r"^[*•\-–—\s]+", "", title).strip()
    title = re.sub(r"^(?:\d+[.)]|[IVXLC]+[.)])\s*", "", title, flags=re.IGNORECASE).strip()
    title = title.strip(' "«»“”`*_')
    title = re.sub(
        r"^(название(?:\s+кейса|\s+задания)?|тема(?:\s+кейса|\s+задания)?|case\s+title|title|кейстің\s+атауы|атауы)\s*[:：\-–—]*\s*",
        "",
        title,
        flags=re.IGNORECASE,
    ).strip()
    title = title.strip(' "«»“”`*_:：-–—')
    if title.casefold() in GENERIC_CASE_TITLES:
        return ""
    return title[:MAX_TOPIC_LEN].strip()


def extract_case_title(case_text: str, source_text: str | None = None) -> str:
    lines = [line.strip() for line in (case_text or "").splitlines() if line.strip()]

    for index, line in enumerate(lines[:12]):
        lowered = line.casefold()
        if re.match(r"^(?:\d+[.)]\s*)?(название(?:\s+кейса|\s+задания)?|case\s+title|title|кейстің\s+атауы|атауы)\b", lowered):
            candidate = _clean_case_title(line)
            if candidate:
                return candidate
            if index + 1 < len(lines):
                candidate = _clean_case_title(lines[index + 1])
                if candidate:
                    return candidate

    for line in lines[:8]:
        candidate = _clean_case_title(line)
        if candidate:
            return candidate

    return extract_short_topic(source_text or "")


def extract_short_topic(source_text: str) -> str:
    text = re.sub(r"^Файл:\s*[^\n]+", "", source_text or "").strip()
    text = re.sub(r"\s+", " ", text).strip()
    if not text:
        return "Новый учебный кейс"
    first_sentence = re.split(r"[.!?]\s+|\n", text, maxsplit=1)[0].strip()
    return _clean_case_title(first_sentence) or "Новый учебный кейс"


HINT_HEADING_RE = re.compile(
    r"^\s*(?:\d+[.)]\s*)?(?:подсказка(?:\s+для\s+студента)?|student\s+hint|hint|студентке\s+арналған\s+кеңес|кеңес)\s*[:：\-–—]*\s*$",
    flags=re.IGNORECASE,
)


def split_case_text_and_hint(case_text: str) -> tuple[str, str | None]:
    """Убирает подсказку из текста кейса и сохраняет её отдельно.
    В Telegram подсказка открывается только по кнопке «Подсказка».
    """
    lines = (case_text or "").splitlines()

    inline_re = re.compile(
        r"^\s*(?:\d+[.)]\s*)?(?:подсказка(?:\s+для\s+студента)?|student\s+hint|hint|студентке\s+арналған\s+кеңес|кеңес)\s*[:：\-–—]\s*(.+)$",
        flags=re.IGNORECASE,
    )

    for i, line in enumerate(lines):
        stripped = line.strip()

        inline_match = inline_re.match(stripped)
        if inline_match:
            visible = "\n".join(lines[:i]).strip()
            hint = inline_match.group(1).strip()
            return visible or (case_text or "").strip(), hint or None

        if HINT_HEADING_RE.match(stripped):
            visible = "\n".join(lines[:i]).strip()
            hint = "\n".join(lines[i + 1:]).strip()
            hint = re.sub(r"^[•\-–—\s]+", "", hint).strip()
            return visible or (case_text or "").strip(), hint or None

    return (case_text or "").strip(), None


def extract_saved_hint(case_record_or_text) -> str | None:
    if isinstance(case_record_or_text, dict):
        if case_record_or_text.get("hint_text"):
            return str(case_record_or_text.get("hint_text")).strip()
        case_text = case_record_or_text.get("case_text") or ""
    else:
        case_text = str(case_record_or_text or "")
    _, hint = split_case_text_and_hint(case_text)
    return hint


async def send_saved_hint(chat_id: int, context: ContextTypes.DEFAULT_TYPE, lang: str) -> None:
    hint = context.user_data.get("last_hint_text")
    if not hint:
        hint = extract_saved_hint(context.user_data.get("last_case_text") or "")
    if not hint:
        await context.bot.send_message(chat_id=chat_id, text=t(lang, "hint_empty"))
        return
    await context.bot.send_message(chat_id=chat_id, text=f"{t(lang, 'hint_title')}\n\n{hint}")


def load_case_to_context(context: ContextTypes.DEFAULT_TYPE, case_record: dict) -> None:
    context.user_data["last_case_id"] = case_record.get("id")
    context.user_data["last_case_text"] = case_record.get("case_text")
    context.user_data["task_topic"] = case_record.get("task_topic")
    context.user_data["last_case_timestamp"] = case_record.get("timestamp")
    context.user_data["last_source_text"] = case_record.get("source_text")
    context.user_data["last_source_type"] = case_record.get("source_type")
    context.user_data["last_source_name"] = case_record.get("source_name")
    context.user_data["last_difficulty"] = case_record.get("difficulty")
    context.user_data["last_hint_text"] = case_record.get("hint_text") or extract_saved_hint(case_record)


def make_safe_pdf_filename(title: str | None, fallback: str = "case") -> str:
    raw_title = (title or "").strip() or fallback
    raw_title = re.sub(r"^(название задания|название кейса|title|тақырып)\s*[:：-]\s*", "", raw_title, flags=re.IGNORECASE)
    safe = re.sub(r"[\\/:*?\"<>|]+", " ", raw_title)
    safe = re.sub(r"\s+", "_", safe).strip("._- ")
    safe = safe[:90].strip("._- ") or fallback
    if not safe.casefold().endswith(".pdf"):
        safe += ".pdf"
    return safe


def extract_pdf_title(case_text: str, metadata: dict) -> str:
    topic = metadata.get("task_topic") or metadata.get("topic")
    if topic and str(topic).strip() not in {"-", ""}:
        return str(topic).strip()
    for line in (case_text or "").splitlines():
        line = line.strip().strip("#*•-–— ")
        if line:
            return line
    return f"case_{metadata.get('id', 'latest')}"


async def send_case_pdf(chat_id: int, context: ContextTypes.DEFAULT_TYPE, lang: str, case_text: str, metadata: dict) -> None:
    tmp_dir = Path("tmp")
    tmp_dir.mkdir(exist_ok=True)
    pdf_title = extract_pdf_title(case_text, metadata)
    pdf_filename = make_safe_pdf_filename(pdf_title, fallback=f"case_{metadata.get('id', 'latest')}")
    pdf_path = tmp_dir / pdf_filename

    create_case_pdf(
        str(pdf_path),
        case_text,
        metadata={
            "generated_at": metadata.get("generated_at") or format_datetime_local(metadata.get("timestamp") or datetime.now(timezone.utc)),
            "topic": pdf_title,
        },
        language=lang,
    )

    with pdf_path.open("rb") as f:
        await context.bot.send_document(chat_id=chat_id, document=f, filename=pdf_filename, caption=t(lang, "pdf_saved"))



def make_safe_docx_filename(title: str | None, fallback: str = "case") -> str:
    raw_title = (title or "").strip() or fallback
    raw_title = re.sub(r"^(название задания|название кейса|title|тақырып)\s*[:：-]\s*", "", raw_title, flags=re.IGNORECASE)
    safe = re.sub(r"[\\/:*?\"<>|]+", " ", raw_title)
    safe = re.sub(r"\s+", "_", safe).strip("._- ")
    safe = safe[:90].strip("._- ") or fallback
    if not safe.casefold().endswith(".docx"):
        safe += ".docx"
    return safe


async def send_case_word(chat_id: int, context: ContextTypes.DEFAULT_TYPE, lang: str, case_text: str, metadata: dict) -> None:
    tmp_dir = Path("tmp")
    tmp_dir.mkdir(exist_ok=True)
    title = extract_pdf_title(case_text, metadata)
    filename = make_safe_docx_filename(title, fallback=f"case_{metadata.get('id', 'latest')}")
    path = tmp_dir / filename
    source_label = metadata.get("source_label")
    create_case_docx(
        str(path),
        case_text,
        metadata={
            "generated_at": metadata.get("generated_at") or format_datetime_local(metadata.get("timestamp") or datetime.now(timezone.utc)),
            "topic": title,
            "difficulty": metadata.get("difficulty"),
            "source": source_label,
        },
        language=lang,
    )
    with path.open("rb") as f:
        await context.bot.send_document(chat_id=chat_id, document=f, filename=filename, caption=t(lang, "word_saved"))


def source_label(lang: str, source_type: str | None, source_name: str | None) -> str:
    if source_type in {"file", "own_file"}:
        return t(lang, "source_file").format(name=source_name or "file")
    if source_type == "manual":
        return t(lang, "source_manual")
    return t(lang, "source_message")


def share_code(case_id: int | str | None) -> str:
    try:
        value = int(case_id or 0)
    except (TypeError, ValueError):
        value = 0
    return f"CASE-{value:04d}"


def parse_share_code(value: str | None) -> int | None:
    match = re.fullmatch(r"\s*CASE-(\d{1,10})\s*", value or "", flags=re.IGNORECASE)
    if not match:
        return None
    return int(match.group(1))


async def send_share_case_message(chat_id: int, context: ContextTypes.DEFAULT_TYPE, lang: str) -> None:
    case_id = context.user_data.get("last_case_id")
    title = context.user_data.get("task_topic") or "Кейс"
    if not case_id:
        await context.bot.send_message(chat_id=chat_id, text=t(lang, "no_case_to_share"))
        return
    record = get_case_by_id(case_id)
    if record and record.get("source_type") in {"manual", "own_file"}:
        await context.bot.send_message(chat_id=chat_id, text=t(lang, "no_case_to_share"))
        return
    code = share_code(case_id)
    await context.bot.send_message(
        chat_id=chat_id,
        text=t(lang, "share_case_text").format(title=title, code=code),
    )


async def open_case_by_code(update: Update, context: ContextTypes.DEFAULT_TYPE):
    lang = get_lang(context)
    code_text = (update.message.text or "").strip()
    case_id = parse_share_code(code_text)
    if not case_id:
        return None

    record = get_case_by_id(case_id)
    if not record or record.get("source_type") in {"manual", "own_file"}:
        await update.message.reply_text(t(lang, "shared_case_not_found"), reply_markup=main_menu_keyboard(lang))
        return

    load_case_to_context(context, record)
    code = share_code(case_id)
    await send_long_message(update.effective_chat.id, context, f"{t(lang, 'shared_case_opened').format(code=code)}\nКод кейса: {code}\n\n{record['case_text']}")
    await update.message.reply_text(t(lang, "case_actions_prompt"), reply_markup=case_actions_keyboard(lang))


async def send_saved_source(chat_id: int, context: ContextTypes.DEFAULT_TYPE, lang: str) -> None:
    source_text = context.user_data.get("last_source_text")
    if not source_text:
        await context.bot.send_message(chat_id=chat_id, text=t(lang, "source_empty"))
        return
    label = source_label(lang, context.user_data.get("last_source_type"), context.user_data.get("last_source_name"))
    await send_long_message(chat_id, context, f"{t(lang, 'source_title')}\nИсточник: {label}\n\n{source_text}")


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    keyboard = [[
        InlineKeyboardButton("🇷🇺 Русский", callback_data="set_lang_ru"),
        InlineKeyboardButton("🇬🇧 English", callback_data="set_lang_en"),
        InlineKeyboardButton("🇰🇿 Қазақша", callback_data="set_lang_kk"),
    ]]
    await update.message.reply_text("Выберите язык интерфейса / Choose interface language / Тілді таңдаңыз:", reply_markup=InlineKeyboardMarkup(keyboard))


async def language_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    if q.data == "set_lang_ru":
        context.user_data["lang"] = "ru"
    elif q.data == "set_lang_en":
        context.user_data["lang"] = "en"
    elif q.data == "set_lang_kk":
        context.user_data["lang"] = "kk"

    lang = get_lang(context)
    save_user_settings(user_id=q.from_user.id, language=lang)
    logger.info("Language changed | user_id=%s | lang=%s", q.from_user.id, lang)
    await q.edit_message_text(f"{t(lang, 'start_greeting')}\n\n{t(lang, 'language_changed')}")
    await show_main_menu(q.message.chat.id, context, lang)


async def help_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    lang = get_lang(context)
    await update.message.reply_text(t(lang, "help"), reply_markup=main_menu_keyboard(lang))


async def menu_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    lang = get_lang(context)
    await show_main_menu(update.effective_chat.id, context, lang)


async def history_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    lang = get_lang(context)
    # История показывает обычные кейсы, сгенерированные ИИ.
    items = get_user_cases_by_source(update.effective_user.id, source_kind="generated", limit=5)
    if not items:
        await update.message.reply_text(t(lang, "history_empty"), reply_markup=main_menu_keyboard(lang))
        return

    lines = [t(lang, "history_title"), ""]
    keyboard = []
    for index, item in enumerate(items, start=1):
        topic = item.get("task_topic") or "-"
        date_value = format_datetime_local(item.get("timestamp"))
        lines.append(t(lang, "history_item").format(index=index, topic=topic))
        lines.append(
            t(lang, "history_meta").format(date=date_value or "-")
            + f" · Статус: {review_status_label(item)} · Сложность: {difficulty_label(lang, item.get('difficulty'))}"
        )
        lines.append("")

        case_id = item.get("id")
        keyboard.append([
            InlineKeyboardButton(f"{t(lang, 'history_btn_view')} #{index}", callback_data=f"history_open_{case_id}"),
            InlineKeyboardButton(f"PDF #{index}", callback_data=f"history_pdf_{case_id}"),
            InlineKeyboardButton(f"DOCX #{index}", callback_data=f"history_word_{case_id}"),
        ])
        keyboard.append([
            InlineKeyboardButton(f"{t(lang, 'btn_show_hint')} #{index}", callback_data=f"history_hint_{case_id}"),
            InlineKeyboardButton(f"{t(lang, 'history_btn_check')} #{index}", callback_data=f"history_check_{case_id}"),
        ])

    await update.message.reply_text("\n".join(lines), reply_markup=InlineKeyboardMarkup(keyboard))
    await update.message.reply_text(t(lang, "menu_title"), reply_markup=main_menu_keyboard(lang))


async def history_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    lang = get_lang(context)
    try:
        action, case_id_str = (q.data or "").rsplit("_", 1)
        case_id = int(case_id_str)
    except ValueError:
        await q.message.reply_text(t(lang, "error_generic"))
        return

    record = get_user_case_by_id(q.from_user.id, case_id)
    if not record:
        await q.message.reply_text(t(lang, "history_empty"))
        return

    load_case_to_context(context, record)

    if action == "history_open":
        await send_long_message(q.message.chat.id, context, f"{t(lang, 'history_opened')}\n\n{record['case_text']}")
        await context.bot.send_message(chat_id=q.message.chat.id, text=t(lang, "history_actions"), reply_markup=case_actions_keyboard(lang))
        return

    if action == "history_pdf":
        await send_case_pdf(q.message.chat.id, context, lang, record["case_text"], {
            "id": record.get("id"),
            "timestamp": record.get("timestamp"),
            "task_topic": record.get("task_topic"),
        })
        return

    if action == "history_word":
        await send_case_word(q.message.chat.id, context, lang, record["case_text"], {
            "id": record.get("id"),
            "timestamp": record.get("timestamp"),
            "task_topic": record.get("task_topic"),
            "difficulty": difficulty_label(lang, record.get("difficulty")),
            "source_label": source_label(lang, record.get("source_type"), record.get("source_name")),
        })
        return

    if action == "history_hint":
        await send_saved_hint(q.message.chat.id, context, lang)
        return

    if action == "history_check":
        await q.message.reply_text(t(lang, "ask_solution_extended"), reply_markup=ReplyKeyboardRemove())
        context.user_data["awaiting_solution"] = True
        return


async def ask_case_input(update: Update, context: ContextTypes.DEFAULT_TYPE):
    lang = get_lang(context)
    for key in ("last_case_text", "last_case_id", "task_topic", "last_source_text", "last_source_type", "last_source_name", "last_hint_text"):
        context.user_data.pop(key, None)
    context.user_data.pop("awaiting_solution", None)
    await update.message.reply_text(t(lang, "ask_case_source"), reply_markup=ReplyKeyboardMarkup([[t(lang, "btn_main_menu")]], resize_keyboard=True))
    return CASE_INPUT


async def ask_difficulty(update: Update, context: ContextTypes.DEFAULT_TYPE):
    lang = get_lang(context)
    await update.message.reply_text(t(lang, "choose_difficulty"), reply_markup=difficulty_keyboard(lang))
    return CASE_DIFFICULTY


async def generate_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    stored = get_user_settings(update.effective_user.id)
    if stored and stored.get("language") and "lang" not in context.user_data:
        context.user_data["lang"] = stored["language"]
    context.user_data["manual_case_mode"] = False
    return await ask_difficulty(update, context)


async def difficulty_step(update: Update, context: ContextTypes.DEFAULT_TYPE):
    common = await handle_common_buttons(update, context)
    if common is not None:
        return common
    lang = get_lang(context)
    code = difficulty_code(lang, (update.message.text or "").strip())
    if not code:
        await update.message.reply_text(t(lang, "choose_difficulty"), reply_markup=difficulty_keyboard(lang))
        return CASE_DIFFICULTY
    context.user_data["last_difficulty"] = code
    await update.message.reply_text(t(lang, "difficulty_saved").format(difficulty=difficulty_label(lang, code)))
    return await ask_case_input(update, context)


async def handle_common_buttons(update: Update, context: ContextTypes.DEFAULT_TYPE):
    lang = get_lang(context)
    text = (update.message.text or "").strip()
    if text == t(lang, "btn_main_menu"):
        await show_main_menu(update.effective_chat.id, context, lang)
        return ConversationHandler.END
    if text == t(lang, "btn_history"):
        await history_cmd(update, context)
        return ConversationHandler.END
    if text == t(lang, "btn_help"):
        await help_cmd(update, context)
        return ConversationHandler.END
    if text == t(lang, "btn_progress"):
        await progress_cmd(update, context)
        return ConversationHandler.END
    if text == t(lang, "btn_change_language"):
        await start(update, context)
        return ConversationHandler.END
    return None


async def process_case_text_or_file(update: Update) -> tuple[str, str, str | None]:
    if update.message.text:
        text = update.message.text.strip()
        if len(text) > MAX_INPUT_TEXT_LEN:
            return "__TOO_LONG__", "message", None
        return text, "message", None
    if update.message.document:
        file_name = update.message.document.file_name or "uploaded_file"
        return await read_uploaded_document_text(update.message.document), "file", file_name
    return "", "message", None


async def case_input_step(update: Update, context: ContextTypes.DEFAULT_TYPE):
    common = await handle_common_buttons(update, context)
    if common is not None:
        return common

    lang = get_lang(context)
    try:
        source_text, source_type, source_name = await process_case_text_or_file(update)
    except ValueError as exc:
        code = str(exc)
        if code in {"pdf_dependency_missing", "docx_dependency_missing"}:
            await update.message.reply_text(t(lang, "file_dependency_missing"))
        elif code == "empty_file":
            await update.message.reply_text(t(lang, "empty_file"))
        else:
            await update.message.reply_text(t(lang, "unsupported_file"))
        return CASE_INPUT

    if source_text == "__TOO_LONG__":
        await update.message.reply_text(t(lang, "input_too_long"))
        return CASE_INPUT
    if not source_text.strip():
        await update.message.reply_text(t(lang, "empty_case_source"))
        return CASE_INPUT

    topic = extract_short_topic(source_text)
    context.user_data["task_topic"] = topic

    await update.message.reply_text(t(lang, "generating_case"), reply_markup=ReplyKeyboardRemove())
    await context.bot.send_chat_action(chat_id=update.effective_chat.id, action=ChatAction.TYPING)

    try:
        difficulty = context.user_data.get("last_difficulty") or "medium"
        case_text = await generate_case(source_text, language=lang, difficulty=difficulty)
        case_text = clean_ai_text(case_text)
        case_text, hint_text = split_case_text_and_hint(case_text)
        topic = extract_case_title(case_text, source_text)
        context.user_data["task_topic"] = topic
    except AIServiceError as e:
        logger.exception("AI generation error | user_id=%s", update.effective_user.id)
        if e.status_code == 402:
            await update.message.reply_text(t(lang, "error_402"))
        elif e.status_code == 429:
            await update.message.reply_text(t(lang, "error_429"))
        elif e.status_code == 408:
            await update.message.reply_text(t(lang, "error_timeout"))
        else:
            await update.message.reply_text(t(lang, "error_generic"))
        await show_main_menu(update.effective_chat.id, context, lang)
        return ConversationHandler.END

    record = save_case(
        user_id=update.effective_user.id,
        language=lang,
        direction="-",
        level="-",
        goal=topic,
        case_text=case_text,
        task_type=None,
        source_type=source_type,
        source_name=source_name,
        source_text=source_text,
        difficulty=context.user_data.get("last_difficulty") or "medium",
        review_status="unchecked",
        hint_text=hint_text,
    )
    load_case_to_context(context, record)
    logger.info("Case generated | user_id=%s | topic=%s", update.effective_user.id, topic)

    await send_long_message(update.effective_chat.id, context, f"{t(lang, 'case_ready')}\n\n{case_text}")
    await update.message.reply_text(t(lang, "case_actions_prompt"), reply_markup=case_actions_keyboard(lang))
    return SOLUTION


async def process_solution_text_or_file(update: Update) -> str | None:
    if update.message.text:
        text = update.message.text.strip()
        if len(text) > MAX_INPUT_TEXT_LEN:
            return "__TOO_LONG__"
        return text
    if update.message.document:
        return await read_uploaded_document_text(update.message.document)
    return ""


async def ask_solution(update: Update, context: ContextTypes.DEFAULT_TYPE):
    lang = get_lang(context)
    context.user_data["awaiting_solution"] = True
    await update.message.reply_text(t(lang, "ask_solution_extended"), reply_markup=ReplyKeyboardRemove())
    return SOLUTION


async def solution_step(update: Update, context: ContextTypes.DEFAULT_TYPE):
    lang = get_lang(context)
    text = (update.message.text or "").strip() if update.message else ""

    if text == t(lang, "btn_main_menu"):
        await update.message.reply_text(t(lang, "solution_cancelled"), reply_markup=ReplyKeyboardRemove())
        await show_main_menu(update.effective_chat.id, context, lang)
        context.user_data["awaiting_solution"] = False
        return ConversationHandler.END
    if text == t(lang, "btn_history"):
        context.user_data["awaiting_solution"] = False
        await history_cmd(update, context)
        return ConversationHandler.END
    if text == t(lang, "btn_progress"):
        context.user_data["awaiting_solution"] = False
        await progress_cmd(update, context)
        return ConversationHandler.END
    if text == t(lang, "btn_show_hint"):
        await send_saved_hint(update.effective_chat.id, context, lang)
        return SOLUTION
    if text == t(lang, "btn_share_case"):
        await send_share_case_message(update.effective_chat.id, context, lang)
        return SOLUTION
    if text == t(lang, "btn_generate_new"):
        context.user_data["awaiting_solution"] = False
        return await ask_difficulty(update, context)
    if text in {t(lang, "btn_save_pdf"), t(lang, "btn_save_word")}:
        case_text = context.user_data.get("last_case_text")
        if not case_text:
            await update.message.reply_text(t(lang, "no_case_to_save"))
            return SOLUTION
        metadata = {
            "id": context.user_data.get("last_case_id"),
            "timestamp": context.user_data.get("last_case_timestamp"),
            "task_topic": context.user_data.get("task_topic"),
            "difficulty": difficulty_label(lang, context.user_data.get("last_difficulty")),
            "source_label": source_label(lang, context.user_data.get("last_source_type"), context.user_data.get("last_source_name")),
        }
        if text == t(lang, "btn_save_pdf"):
            await send_case_pdf(update.effective_chat.id, context, lang, case_text, metadata)
        else:
            await send_case_word(update.effective_chat.id, context, lang, case_text, metadata)
        return SOLUTION
    if text in {t(lang, "btn_check_solution"), t(lang, "btn_send_another_solution")}:
        return await ask_solution(update, context)

    if not context.user_data.get("awaiting_solution"):
        if text in {t(lang, "btn_help"), t(lang, "btn_change_language")}:
            common = await handle_common_buttons(update, context)
            if common is not None:
                return common
        if text:
            await update.message.reply_text(t(lang, "case_actions_prompt"), reply_markup=case_actions_keyboard(lang))
        return SOLUTION

    case_text = context.user_data.get("last_case_text")
    if not case_text:
        await update.message.reply_text(t(lang, "no_case_to_check"), reply_markup=ReplyKeyboardRemove())
        await show_main_menu(update.effective_chat.id, context, lang)
        context.user_data["awaiting_solution"] = False
        return ConversationHandler.END

    try:
        solution = await process_solution_text_or_file(update)
    except ValueError as exc:
        code = str(exc)
        if code in {"pdf_dependency_missing", "docx_dependency_missing"}:
            await update.message.reply_text(t(lang, "file_dependency_missing"))
        elif code == "empty_file":
            await update.message.reply_text(t(lang, "empty_file"))
        else:
            await update.message.reply_text(t(lang, "unsupported_file"))
        return SOLUTION

    if solution == "__TOO_LONG__":
        await update.message.reply_text(t(lang, "input_too_long"))
        return SOLUTION
    if solution is None:
        await show_main_menu(update.effective_chat.id, context, lang)
        context.user_data["awaiting_solution"] = False
        return ConversationHandler.END
    if not solution.strip():
        await update.message.reply_text(t(lang, "empty_solution"))
        return SOLUTION

    await context.bot.send_chat_action(chat_id=update.effective_chat.id, action=ChatAction.TYPING)
    try:
        feedback = await evaluate_solution(case_text, solution, language=lang)
        feedback = clean_ai_text(feedback)
    except AIServiceError as e:
        logger.exception("AI evaluation error | user_id=%s", update.effective_user.id)
        if e.status_code == 402:
            await update.message.reply_text(t(lang, "error_402"))
        elif e.status_code == 429:
            await update.message.reply_text(t(lang, "error_429"))
        elif e.status_code == 408:
            await update.message.reply_text(t(lang, "error_timeout"))
        else:
            await update.message.reply_text(t(lang, "error_generic"))
        await show_main_menu(update.effective_chat.id, context, lang)
        context.user_data["awaiting_solution"] = False
        return ConversationHandler.END

    save_solution_feedback(update.effective_user.id, case_text, solution, feedback)
    logger.info("Solution checked | user_id=%s | case_id=%s", update.effective_user.id, context.user_data.get("last_case_id"))
    context.user_data["awaiting_solution"] = False
    await send_long_message(update.effective_chat.id, context, f"{t(lang, 'solution_feedback')}\n\n{feedback}")
    await update.message.reply_text(t(lang, "solution_actions_prompt"), reply_markup=solution_actions_keyboard(lang))
    return SOLUTION


async def post_conversation_router(update: Update, context: ContextTypes.DEFAULT_TYPE):
    lang = get_lang(context)
    text = (update.message.text or "").strip() if update.message and update.message.text else ""
    action_texts = {
        t(lang, "btn_check_solution"), t(lang, "btn_send_another_solution"),
        t(lang, "btn_save_pdf"), t(lang, "btn_save_word"), t(lang, "btn_show_hint"), t(lang, "btn_share_case"),
        t(lang, "btn_history"), t(lang, "btn_progress"), t(lang, "btn_main_menu"),
    }
    menu_texts = {
        t(lang, "btn_generate"), t(lang, "btn_history"),
        t(lang, "btn_progress"), t(lang, "btn_change_language"), t(lang, "btn_help"),
        t(lang, "btn_save_pdf"), t(lang, "btn_save_word"), t(lang, "btn_show_hint"), t(lang, "btn_share_case"), t(lang, "btn_main_menu")
    }

    if parse_share_code(text):
        return await open_case_by_code(update, context)
    if context.user_data.get("awaiting_solution") or text in action_texts:
        return await solution_step(update, context)
    if text in menu_texts:
        return await handle_menu_buttons(update, context)
    if update.message.document or (text and not context.user_data.get("last_case_text")):
        return await case_input_step(update, context)
    if text:
        await update.message.reply_text(t(lang, "case_actions_prompt"), reply_markup=case_actions_keyboard(lang))
    return None


async def pdf_button_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    lang = get_lang(context)
    case_text = context.user_data.get("last_case_text")
    if not case_text:
        await update.message.reply_text(t(lang, "no_case_to_save"))
        return
    await send_case_pdf(update.effective_chat.id, context, lang, case_text, {
        "id": context.user_data.get("last_case_id"),
        "timestamp": context.user_data.get("last_case_timestamp"),
        "task_topic": context.user_data.get("task_topic"),
    })


async def history_button_fallback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await history_cmd(update, context)
    return ConversationHandler.END



async def progress_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    lang = get_lang(context)
    stats = get_user_progress(update.effective_user.id)

    total = stats.get("total_cases", 0) or 0
    generated = stats.get("generated_cases", 0) or 0
    checked = stats.get("checked_cases", 0) or 0
    unchecked = stats.get("unchecked_cases", 0) or 0

    text = (
        f"{t(lang, 'progress_title')}\n\n"
        + t(lang, "progress_text").format(
            total=total,
            generated=generated,
            checked=checked,
            unchecked=unchecked,
            last=format_datetime_local(stats.get("last_created_at")),
        )
    )

    await update.message.reply_text(
        text,
        reply_markup=progress_keyboard(lang),
    )


async def cancel_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    lang = get_lang(context)
    context.user_data["awaiting_solution"] = False
    await update.message.reply_text(t(lang, "cancelled"), reply_markup=ReplyKeyboardRemove())
    await show_main_menu(update.effective_chat.id, context, lang)
    return ConversationHandler.END


async def handle_menu_buttons(update: Update, context: ContextTypes.DEFAULT_TYPE):
    lang = get_lang(context)
    text = (update.message.text or "").strip()
    if text == t(lang, "btn_generate"):
        return await generate_cmd(update, context)
    if text == t(lang, "btn_history"):
        await history_cmd(update, context)
        return
    if text == t(lang, "btn_progress"):
        await progress_cmd(update, context)
        return
    if text == t(lang, "btn_change_language"):
        await start(update, context)
        return
    if text == t(lang, "btn_help"):
        await help_cmd(update, context)
        return
    if text == t(lang, "btn_save_pdf"):
        await pdf_button_handler(update, context)
        return
    if text == t(lang, "btn_save_word"):
        case_text = context.user_data.get("last_case_text")
        if not case_text:
            await update.message.reply_text(t(lang, "no_case_to_save"))
            return
        await send_case_word(update.effective_chat.id, context, lang, case_text, {
            "id": context.user_data.get("last_case_id"),
            "timestamp": context.user_data.get("last_case_timestamp"),
            "task_topic": context.user_data.get("task_topic"),
            "difficulty": difficulty_label(lang, context.user_data.get("last_difficulty")),
            "source_label": source_label(lang, context.user_data.get("last_source_type"), context.user_data.get("last_source_name")),
        })
        return
    if text == t(lang, "btn_show_hint"):
        await send_saved_hint(update.effective_chat.id, context, lang)
        return
    if text == t(lang, "btn_share_case"):
        await send_share_case_message(update.effective_chat.id, context, lang)
        return
    if text == t(lang, "btn_main_menu"):
        await show_main_menu(update.effective_chat.id, context, lang)
        return


async def error_handler(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    logger.exception("Unhandled error", exc_info=context.error)


def main():
    setup_logging()
    init_storage()
    request = HTTPXRequest(connect_timeout=30.0, read_timeout=30.0, write_timeout=30.0, pool_timeout=30.0)
    app: Application = ApplicationBuilder().token(TELEGRAM_TOKEN).request(request).get_updates_request(request).build()
    history_button_pattern = r"^(📚 История|📚 History|📚 Тарих)$"

    conv = ConversationHandler(
        entry_points=[
            CommandHandler("generate", generate_cmd),
            MessageHandler(filters.TEXT & filters.Regex(r"^(✨ Сгенерировать задание|✨ Generate task|✨ Тапсырма жасау|🔁 Новое задание|🔁 New task|🔁 Жаңа тапсырма)$"), generate_cmd),
        ],
        states={
            CASE_DIFFICULTY: [MessageHandler(filters.TEXT & ~filters.COMMAND, difficulty_step)],
            CASE_INPUT: [MessageHandler((filters.TEXT | filters.Document.ALL) & ~filters.COMMAND, case_input_step)],
            SOLUTION: [MessageHandler((filters.TEXT | filters.Document.ALL) & ~filters.COMMAND, solution_step)],
        },
        fallbacks=[
            CommandHandler("cancel", cancel_cmd),
            CommandHandler("menu", menu_cmd),
            CommandHandler("history", history_cmd),
            MessageHandler(filters.TEXT & filters.Regex(history_button_pattern), history_button_fallback),
        ],
        allow_reentry=True,
    )

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_cmd))
    app.add_handler(CommandHandler("history", history_cmd))
    app.add_handler(CommandHandler("progress", progress_cmd))
    app.add_handler(CommandHandler("menu", menu_cmd))
    app.add_handler(MessageHandler(filters.TEXT & filters.Regex(r"^\s*CASE-\d{1,10}\s*$"), open_case_by_code))
    app.add_handler(CallbackQueryHandler(language_callback, pattern=r"^set_lang_"))
    app.add_handler(CallbackQueryHandler(history_callback, pattern=r"^history_(open|pdf|word|hint|check)_\d+$"))
    app.add_handler(conv)
    app.add_handler(MessageHandler(filters.TEXT & filters.Regex(history_button_pattern), history_button_fallback))
    app.add_handler(MessageHandler((filters.TEXT | filters.Document.ALL) & ~filters.COMMAND, post_conversation_router))
    app.add_error_handler(error_handler)

    logger.info("Bot is running (long polling)...")
    try:
        app.run_polling(drop_pending_updates=True)
    except TimedOut:
        logger.exception("Telegram API timeout during startup")
        print("Ошибка: бот не смог подключиться к Telegram API (TimedOut). Проверь интернет, VPN/прокси, firewall и попробуй ещё раз.")
    except NetworkError as e:
        logger.exception("Network error during startup")
        print(f"Ошибка сети при запуске бота: {e}")


if __name__ == "__main__":
    main()
