import os
from pathlib import Path
from typing import Dict, Any
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

try:
    from docx import Document
except Exception:  # dependency is installed from requirements.txt in Docker
    Document = None


TEXTS: Dict[str, Dict[str, str]] = {
    "ru": {
        "start_greeting": "Привет! Я бот, который генерирует учебные задания с помощью ИИ.",
        "start_choose_lang": "Выберите язык интерфейса:",
        "help": (
            "Я генерирую учебные кейсы по вашему сообщению или файлу.\n\n"
            "Что умеет бот:\n"
            "• создавать кейс по обычному тексту или файлу;\n"
            "• проверять ваше решение;\n"
            "• сохранять задание в PDF;\n"
            "• показывать историю последних заданий.\n\n"
            "Команды:\n"
            "/start – выбрать язык\n"
            "/generate – сгенерировать задание\n"
            "/history – история последних заданий\n"
            "/menu – главное меню\n"
            "/help – помощь\n"
            "/cancel – отменить текущий диалог"
        ),
        "choose_specialty": "Отправьте сообщение или файл, по которому нужно создать учебный кейс:",
        "choose_level": "Отправьте материал для генерации кейса:",
        "choose_task_type": "Отправьте материал для генерации кейса:",
        "choose_task_topic_prefix": "Отправьте сообщение или файл, по которому нужно создать учебный кейс.",
        "topic_hint": "Можно отправить текст, код, .txt, .md, .py, .json, .csv, .docx или .pdf.",
        "ask_case_source": "Отправьте сообщение или файл, по которому нужно сгенерировать учебный кейс.\n\nПоддерживаются: текст, код, TXT, MD, JSON, CSV, PDF и DOCX.",
        "empty_case_source": "Материал пустой. Напишите сообщение или отправьте файл.",
        "empty_file": "Не удалось прочитать текст из файла. Попробуйте другой файл или отправьте текст сообщением.",
        "file_dependency_missing": "Для чтения PDF/DOCX нужны зависимости pypdf и python-docx. Они добавлены в requirements.txt — пересоберите контейнер.",
        "btn_level_beginner": "Начальный",
        "btn_level_intermediate": "Средний",
        "btn_level_advanced": "Продвинутый",
        "btn_type_theory": "📘 Теоретическое",
        "btn_type_practice": "🛠 Практическое",
        "btn_back": "⬅ Назад",
        "btn_generate": "✨ Сгенерировать задание",
        "btn_main_menu": "🏠 Главное меню",
        "btn_check_solution": "📝 Отправить решение",
        "btn_history": "📚 История",
        "btn_change_language": "🌐 Сменить язык",
        "btn_help": "ℹ️ Помощь",
        "btn_save_pdf": "💾 Сохранить в PDF",
        "btn_save_word": "💾 Сохранить в DOCX",
        "btn_share_case": "🔗 Поделиться кейсом",
        "btn_show_hint": "💡 Подсказка",
        "btn_show_source": "👁 Исходный материал",
        "btn_progress": "📊 Прогресс",
        "btn_delete_history": "🗑 Удалить историю",
        "choose_difficulty": "Выберите уровень сложности кейса:",
        "difficulty_easy": "Лёгкий",
        "difficulty_medium": "Средний",
        "difficulty_hard": "Сложный",
        "difficulty_saved": "Сложность: {difficulty}",
        "source_message": "сообщение пользователя",
        "source_file": "файл {name}",
        "source_manual": "свой кейс",
        "source_title": "Исходный материал:",
        "source_empty": "Исходный материал не сохранён.",
        "word_saved": "Отправляю Word-файл с заданием.",
        "progress_title": "📊 Ваша статистика:",
        "progress_text": "Всего кейсов: {total}\nСгенерировано ИИ: {generated}\nПроверено: {checked}\nНе проверено: {unchecked}\nПоследний кейс: {last}",
        "hint_after_case": "Выберите дальнейшее действие ниже.",
        "hint_title": "💡 Подсказка к решению:",
        "hint_empty": "Для этого кейса подсказка пока не сохранена.",
        "btn_generate_new": "🔁 Новое задание",
        "btn_send_another_solution": "📝 Другое решение",
        "hint_generate": "Выберите действие в меню ниже.",
        "generating_case": "Генерирую задание, подождите несколько секунд…",
        "case_ready": "Готово! Вот ваше учебное задание:",
        "case_actions_prompt": "Выберите дальнейшее действие:",
        "solution_actions_prompt": "Что сделать дальше?",
        "no_case_to_save": "Нет задания для сохранения. Сначала сгенерируйте его.",
        "no_case_to_share": "Нет кейса для отправки. Сначала сгенерируйте или откройте кейс.",
        "share_case_text": "Кейс готов для отправки.\n\nНазвание: {title}\nКод кейса: {code}\n\nДругой пользователь может открыть этого Telegram-бота и отправить код {code}.",
        "shared_case_opened": "Открыт кейс по коду {code}:",
        "shared_case_not_found": "Кейс с таким кодом не найден. Проверьте код и попробуйте ещё раз.",
        "pdf_saved": "Отправляю PDF-файл с заданием.",
        "ask_solution_extended": (
            "Теперь отправьте своё решение одним сообщением.\n\n"
            "Можно отправить:\n"
            "• обычный текст;\n"
            "• файл с кодом или текстовый документ (.py, .txt, .md, .json, .csv и др.).\n\n"
            "Чтобы выйти, нажмите «🏠 Главное меню»."
        ),
        "solution_cancelled": "Проверка решения отменена.",
        "no_case_to_check": "Нет задания для проверки. Сначала сгенерируйте его или откройте из истории.",
        "solution_feedback": "Разбор вашего решения:",
        "cancelled": "Диалог отменён.",
        "error_402": "⚠️ Превышен лимит или возникла проблема с тарифом Gemini. Попробуйте позже.",
        "error_429": "⚠️ Слишком много запросов. Подождите немного и попробуйте ещё раз.",
        "error_timeout": "⚠️ Сервис долго не отвечает. Проверьте интернет и повторите попытку чуть позже.",
        "error_network": "⚠️ Не удалось подключиться к сервису. Проверьте интернет или VPN/прокси.",
        "error_generic": "Произошла ошибка при обращении к ИИ. Попробуйте позже.",
        "reuse_prompt": "У вас уже сохранены специальность, уровень и тип задания. Использовать их снова?",
        "saved_specialty": "Специальность",
        "saved_level": "Уровень",
        "saved_task_type": "Тип задания",
        "reuse_yes": "✅ Да, использовать",
        "reuse_no": "✏️ Нет, выбрать заново",
        "empty_solution": "Ответ пустой. Отправьте текст решения или файл.",
        "ready_for_next_case": "Готово. Теперь можно сразу сгенерировать следующее задание.",
        "history_empty": "История пока пустая. Сначала сгенерируйте хотя бы одно задание.",
        "history_title": "Последние задания:",
        "history_item": "#{index}. {topic}",
        "history_meta": "Дата: {date}",
        "history_opened": "Открыто задание из истории:",
        "history_actions": "Выберите действие для этого задания:",
        "history_btn_view": "👁 Открыть",
        "history_btn_pdf": "📄 PDF",
        "history_btn_check": "✅ Проверить решение",
        "language_changed": "Язык интерфейса обновлён.",
        "input_too_long": "Текст слишком длинный. Отправьте более короткий текст или загрузите файл.",
        "unsupported_file": "Поддерживаются текстовые файлы, файлы с кодом, PDF и DOCX.",
        "invalid_specialty": "Пожалуйста, выберите одну из IT-специальностей с клавиатуры.",
        "invalid_task_type": "Пожалуйста, выберите тип задания: теоретическое или практическое.",
        "menu_title": "Главное меню:",
        "case_label": "Задание",
        "pdf_title": "Учебное задание",
        "pdf_generated_at": "Дата генерации",
        "pdf_specialty": "Специальность",
        "pdf_level": "Уровень",
        "pdf_task_type": "Тип задания",
        "pdf_topic": "Тема",
        "pdf_body": "Текст задания",
    },
    "en": {
        "start_greeting": "Hi! I am a bot that generates learning tasks using AI.",
        "start_choose_lang": "Choose interface language:",
        "help": (
            "I generate learning cases from your message or file.\n\n"
            "What the bot can do:\n"
            "• create a case from plain text or a file;\n"
            "• evaluate your solution;\n"
            "• save tasks as PDF;\n"
            "• show recent task history.\n\n"
            "Commands:\n"
            "/start – choose language\n"
            "/generate – generate a task\n"
            "/history – recent tasks\n"
            "/menu – main menu\n"
            "/help – help\n"
            "/cancel – cancel current dialog"
        ),
        "choose_specialty": "Send a message or file to create a learning case from:",
        "choose_level": "Send material for case generation:",
        "choose_task_type": "Send material for case generation:",
        "choose_task_topic_prefix": "Send a message or file to create a learning case from.",
        "topic_hint": "You can send text, code, .txt, .md, .py, .json, .csv, .docx or .pdf.",
        "ask_case_source": "Send a message or file to generate a learning case from.\n\nSupported: text, code, TXT, MD, JSON, CSV, PDF and DOCX.",
        "empty_case_source": "The material is empty. Send a message or a file.",
        "empty_file": "Could not read text from the file. Try another file or send the text as a message.",
        "file_dependency_missing": "PDF/DOCX reading requires pypdf and python-docx. They are added to requirements.txt — rebuild the container.",
        "btn_level_beginner": "Beginner",
        "btn_level_intermediate": "Intermediate",
        "btn_level_advanced": "Advanced",
        "btn_type_theory": "📘 Theoretical",
        "btn_type_practice": "🛠 Practical",
        "btn_back": "⬅ Back",
        "btn_generate": "✨ Generate task",
        "btn_main_menu": "🏠 Main menu",
        "btn_check_solution": "📝 Send solution",
        "btn_history": "📚 History",
        "btn_change_language": "🌐 Change language",
        "btn_help": "ℹ️ Help",
        "btn_save_pdf": "💾 Save as PDF",
        "btn_save_word": "💾 Save as DOCX",
        "btn_share_case": "🔗 Share case",
        "btn_show_hint": "💡 Hint",
        "btn_show_source": "👁 Source material",
        "btn_progress": "📊 Progress",
        "btn_delete_history": "🗑 Delete history",
        "choose_difficulty": "Choose case difficulty:",
        "difficulty_easy": "Easy",
        "difficulty_medium": "Medium",
        "difficulty_hard": "Hard",
        "difficulty_saved": "Difficulty: {difficulty}",
        "source_message": "user message",
        "source_file": "file {name}",
        "source_manual": "own case",
        "source_title": "Source material:",
        "source_empty": "Source material is not saved.",
        "word_saved": "Sending the Word file.",
        "progress_title": "📊 Your statistics:",
        "progress_text": "Total cases: {total}\nGenerated by AI: {generated}\nChecked: {checked}\nUnchecked: {unchecked}\nLast case: {last}",
        "hint_after_case": "Choose the next action below.",
        "hint_title": "💡 Hint for solving:",
        "hint_empty": "No hint has been saved for this case yet.",
        "btn_generate_new": "🔁 New task",
        "btn_send_another_solution": "📝 Another solution",
        "hint_generate": "Choose an action from the menu below.",
        "generating_case": "Generating a task…",
        "case_ready": "Done! Here is your learning task:",
        "case_actions_prompt": "Choose the next action:",
        "solution_actions_prompt": "What would you like to do next?",
        "no_case_to_save": "No task to save. Generate one first.",
        "no_case_to_share": "No case available to share. Generate or open a case first.",
        "share_case_text": "The case is ready to share.\n\nTitle: {title}\nCase code: {code}\n\nAnother user can open this Telegram bot and send the code {code}.",
        "shared_case_opened": "Case opened by code {code}:",
        "shared_case_not_found": "No case found with this code. Check the code and try again.",
        "pdf_saved": "Sending the PDF file.",
        "ask_solution_extended": (
            "Now send your solution in one message.\n\n"
            "You can send:\n"
            "• plain text;\n"
            "• a code file or text document (.py, .txt, .md, .json, .csv, etc.).\n\n"
            "To exit, press “🏠 Main menu”."
        ),
        "solution_cancelled": "Solution check cancelled.",
        "no_case_to_check": "No task available for checking. Generate one first or open it from history.",
        "solution_feedback": "Feedback on your solution:",
        "cancelled": "Dialog cancelled.",
        "error_402": "⚠️ Gemini limit or billing issue. Please try again later.",
        "error_429": "⚠️ Too many requests. Please wait a bit and try again.",
        "error_timeout": "⚠️ The service is taking too long to respond. Please try again later.",
        "error_network": "⚠️ Could not connect to the service. Check your internet or proxy settings.",
        "error_generic": "AI service error. Please try again later.",
        "reuse_prompt": "Your major, level and task type are already saved. Reuse them?",
        "saved_specialty": "Major",
        "saved_level": "Level",
        "saved_task_type": "Task type",
        "reuse_yes": "✅ Yes, reuse",
        "reuse_no": "✏️ No, choose again",
        "empty_solution": "The answer is empty. Send text or a file.",
        "ready_for_next_case": "Done. You can generate the next task right away.",
        "history_empty": "History is empty. Generate at least one task first.",
        "history_title": "Recent tasks:",
        "history_item": "#{index}. {topic}",
        "history_meta": "Date: {date}",
        "history_opened": "Task opened from history:",
        "history_actions": "Choose an action for this task:",
        "history_btn_view": "👁 Open",
        "history_btn_pdf": "📄 PDF",
        "history_btn_check": "✅ Check solution",
        "language_changed": "Interface language updated.",
        "input_too_long": "The text is too long. Send a shorter text or upload a file.",
        "unsupported_file": "Text files, code files, PDF and DOCX are supported.",
        "invalid_specialty": "Please choose one of the IT majors from the keyboard.",
        "invalid_task_type": "Please choose a task type: theoretical or practical.",
        "menu_title": "Main menu:",
        "case_label": "Task",
        "pdf_title": "Learning task",
        "pdf_generated_at": "Generated at",
        "pdf_specialty": "Major",
        "pdf_level": "Level",
        "pdf_task_type": "Task type",
        "pdf_topic": "Topic",
        "pdf_body": "Task text",
    },
    "kk": {
        "start_greeting": "Сәлем! Мен ИИ көмегімен оқу тапсырмаларын жасайтын ботпын.",
        "start_choose_lang": "Интерфейс тілін таңдаңыз:",
        "help": (
            "Мен сіздің хабарламаңыз немесе файлыңыз бойынша оқу кейстерін құрамын.\n\n"
            "Бот не істейді:\n"
            "• жай мәтін немесе файл бойынша кейс жасайды;\n"
            "• шешіміңізді тексереді;\n"
            "• PDF ретінде сақтайды;\n"
            "• соңғы тапсырмалар тарихын көрсетеді.\n\n"
            "Командалар:\n"
            "/start – тілді таңдау\n"
            "/generate – тапсырма жасау\n"
            "/history – соңғы тапсырмалар\n"
            "/menu – басты мәзір\n"
            "/help – көмек\n"
            "/cancel – ағымдағы диалогты тоқтату"
        ),
        "choose_specialty": "Оқу кейсін жасау үшін хабарлама немесе файл жіберіңіз:",
        "choose_level": "Кейс жасауға арналған материал жіберіңіз:",
        "choose_task_type": "Кейс жасауға арналған материал жіберіңіз:",
        "choose_task_topic_prefix": "Оқу кейсін жасау үшін хабарлама немесе файл жіберіңіз.",
        "topic_hint": "Мәтін, код, .txt, .md, .py, .json, .csv, .docx немесе .pdf жіберуге болады.",
        "ask_case_source": "Оқу кейсін жасау үшін хабарлама немесе файл жіберіңіз.\n\nҚолдау табады: мәтін, код, TXT, MD, JSON, CSV, PDF және DOCX.",
        "empty_case_source": "Материал бос. Хабарлама немесе файл жіберіңіз.",
        "empty_file": "Файлдан мәтін оқылмады. Басқа файл жіберіңіз немесе мәтінді хабарлама ретінде жазыңыз.",
        "file_dependency_missing": "PDF/DOCX оқу үшін pypdf және python-docx қажет. Олар requirements.txt файлына қосылды — контейнерді қайта жинаңыз.",
        "btn_level_beginner": "Бастапқы",
        "btn_level_intermediate": "Орта",
        "btn_level_advanced": "Жоғары",
        "btn_type_theory": "📘 Теориялық",
        "btn_type_practice": "🛠 Практикалық",
        "btn_back": "⬅ Артқа",
        "btn_generate": "✨ Тапсырма жасау",
        "btn_main_menu": "🏠 Басты мәзір",
        "btn_check_solution": "📝 Шешімді жіберу",
        "btn_history": "📚 Тарих",
        "btn_change_language": "🌐 Тілді өзгерту",
        "btn_help": "ℹ️ Көмек",
        "btn_save_pdf": "💾 PDF сақтау",
        "btn_save_word": "💾 DOCX ретінде сақтау",
        "btn_share_case": "🔗 Кейспен бөлісу",
        "btn_show_hint": "💡 Кеңес",
        "btn_show_source": "👁 Бастапқы материал",
        "btn_progress": "📊 Прогресс",
        "btn_delete_history": "🗑 Тарихты өшіру",
        "choose_difficulty": "Кейстің қиындық деңгейін таңдаңыз:",
        "difficulty_easy": "Жеңіл",
        "difficulty_medium": "Орта",
        "difficulty_hard": "Күрделі",
        "difficulty_saved": "Қиындық: {difficulty}",
        "source_message": "пайдаланушы хабарламасы",
        "source_file": "файл {name}",
        "source_manual": "өз кейсі",
        "source_title": "Бастапқы материал:",
        "source_empty": "Бастапқы материал сақталмаған.",
        "word_saved": "Word файлы жіберілуде.",
        "progress_title": "📊 Сіздің статистикаңыз:",
        "progress_text": "Барлық кейстер: {total}\nИИ жасаған: {generated}\nТексерілген: {checked}\nТексерілмеген: {unchecked}\nСоңғы кейс: {last}",
        "hint_after_case": "Төменнен келесі әрекетті таңдаңыз.",
        "hint_title": "💡 Шешімге шағын кеңес:",
        "hint_empty": "Бұл кейс үшін кеңес әлі сақталмаған.",
        "btn_generate_new": "🔁 Жаңа тапсырма",
        "btn_send_another_solution": "📝 Басқа шешім",
        "hint_generate": "Төмендегі мәзірден әрекетті таңдаңыз.",
        "generating_case": "Тапсырма жасалуда…",
        "case_ready": "Дайын! Міне сіздің оқу тапсырмаңыз:",
        "case_actions_prompt": "Келесі әрекетті таңдаңыз:",
        "solution_actions_prompt": "Келесі не істегіңіз келеді?",
        "no_case_to_save": "Сақтайтын тапсырма жоқ. Алдымен тапсырма жасаңыз.",
        "no_case_to_share": "Бөлісетін кейс жоқ. Алдымен кейс жасаңыз немесе ашыңыз.",
        "share_case_text": "Кейс жіберуге дайын.\n\nАтауы: {title}\nКейс коды: {code}\n\nБасқа пайдаланушы осы Telegram-ботты ашып, {code} кодын жібере алады.",
        "shared_case_opened": "{code} коды бойынша кейс ашылды:",
        "shared_case_not_found": "Мұндай кодпен кейс табылмады. Кодты тексеріп, қайта көріңіз.",
        "pdf_saved": "PDF файлы жіберілуде.",
        "ask_solution_extended": (
            "Енді шешіміңізді бір хабарламада жіберіңіз.\n\n"
            "Жіберуге болады:\n"
            "• жай мәтін;\n"
            "• код файлы немесе мәтіндік құжат (.py, .txt, .md, .json, .csv және т.б.).\n\n"
            "Шығу үшін «🏠 Басты мәзір» батырмасын басыңыз."
        ),
        "solution_cancelled": "Шешімді тексеру тоқтатылды.",
        "no_case_to_check": "Тексеруге тапсырма жоқ. Алдымен тапсырма жасаңыз немесе тарихтан ашыңыз.",
        "solution_feedback": "Шешіміңіз бойынша талдау:",
        "cancelled": "Диалог тоқтатылды.",
        "error_402": "⚠️ Gemini лимиті немесе тарифіне қатысты мәселе бар. Кейінірек қайталап көріңіз.",
        "error_429": "⚠️ Сұраныс тым көп. Біраз күтіп, қайта көріңіз.",
        "error_timeout": "⚠️ Қызмет тым ұзақ жауап беруде. Кейінірек қайталап көріңіз.",
        "error_network": "⚠️ Қызметке қосылу мүмкін болмады. Интернетті тексеріңіз.",
        "error_generic": "ИИ қызметінде қате пайда болды. Кейінірек қайталап көріңіз.",
        "reuse_prompt": "Сіздің мамандығыңыз, деңгейіңіз және тапсырма түріңіз сақталған. Қайта қолдану керек пе?",
        "saved_specialty": "Мамандық",
        "saved_level": "Деңгей",
        "saved_task_type": "Тапсырма түрі",
        "reuse_yes": "✅ Иә, қолдану",
        "reuse_no": "✏️ Жоқ, қайта таңдау",
        "empty_solution": "Жауап бос. Мәтін немесе файл жіберіңіз.",
        "ready_for_next_case": "Дайын. Енді келесі тапсырманы бірден жасауға болады.",
        "history_empty": "Тарих әзірге бос. Алдымен кемінде бір тапсырма жасаңыз.",
        "history_title": "Соңғы тапсырмалар:",
        "history_item": "#{index}. {topic}",
        "history_meta": "Күні: {date}",
        "history_opened": "Тарихтан ашылған тапсырма:",
        "history_actions": "Осы тапсырма үшін әрекетті таңдаңыз:",
        "history_btn_view": "👁 Ашу",
        "history_btn_pdf": "📄 PDF",
        "history_btn_check": "✅ Шешімді тексеру",
        "language_changed": "Интерфейс тілі жаңартылды.",
        "input_too_long": "Мәтін тым ұзын. Қысқалау мәтін жіберіңіз немесе файлды жүктеңіз.",
        "unsupported_file": "Мәтіндік файлдар, код файлдары, PDF және DOCX қолдау табады.",
        "invalid_specialty": "Пернетақтадан IT мамандығын таңдаңыз.",
        "invalid_task_type": "Тапсырма түрін таңдаңыз: теориялық немесе практикалық.",
        "menu_title": "Басты мәзір:",
        "case_label": "Тапсырма",
        "pdf_title": "Оқу тапсырмасы",
        "pdf_generated_at": "Жасалған уақыты",
        "pdf_specialty": "Мамандық",
        "pdf_level": "Деңгей",
        "pdf_task_type": "Тапсырма түрі",
        "pdf_topic": "Тақырып",
        "pdf_body": "Тапсырма мәтіні",
    },
}



def format_datetime_local(value: object | None, timezone_name: str | None = None) -> str:
    """Format an ISO/datetime value in the project timezone."""
    if value is None or value == "":
        return "—"

    timezone_name = timezone_name or os.getenv("APP_TIMEZONE", "Asia/Oral")
    try:
        target_tz = ZoneInfo(timezone_name)
    except Exception:
        target_tz = ZoneInfo("Asia/Oral")

    if isinstance(value, datetime):
        dt = value
    else:
        raw = str(value).strip()
        if not raw:
            return "—"
        try:
            dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        except ValueError:
            return raw[:16].replace("T", " ")

    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)

    return dt.astimezone(target_tz).strftime("%Y-%m-%d %H:%M")

def t(lang: str, key: str) -> str:
    lang_dict = TEXTS.get(lang) or TEXTS["ru"]
    return lang_dict.get(key) or TEXTS["ru"].get(key, key)


def _register_fonts() -> None:
    """Register a Unicode font for PDF export.

    Without a Cyrillic-capable TrueType font ReportLab falls back to Helvetica,
    and Russian/Kazakh text in sections like assessment criteria becomes black
    squares. Dockerfile installs DejaVu fonts; this function also searches common
    Windows/Linux paths and the whole DejaVu directory as a fallback.
    """
    if "CaseFont" in pdfmetrics.getRegisteredFontNames():
        return

    candidates = [
        Path("fonts/DejaVuSans.ttf"),
        Path("DejaVuSans.ttf"),
        Path("C:/Windows/Fonts/arial.ttf"),
        Path("C:/Windows/Fonts/Arial.ttf"),
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
        Path("/usr/local/share/fonts/DejaVuSans.ttf"),
    ]

    dejavu_dir = Path("/usr/share/fonts/truetype/dejavu")
    if dejavu_dir.exists():
        candidates.extend(sorted(dejavu_dir.glob("*.ttf")))

    for path in candidates:
        if path.exists():
            pdfmetrics.registerFont(TTFont("CaseFont", str(path)))
            return

    raise RuntimeError(
        "Не найден Unicode-шрифт для PDF. Пересоберите Docker-образ: "
        "docker compose up --build. В Dockerfile должен устанавливаться fonts-dejavu-core."
    )


def _clean_pdf_text(value: str) -> str:
    """Remove symbols that often break simple PDF fonts while keeping Cyrillic text."""
    replacements = {
        "\u2022": "-",
        "\u2013": "-",
        "\u2014": "-",
        "\u2212": "-",
        "\u00a0": " ",
        "\t": "    ",
    }
    for old_value, new_value in replacements.items():
        value = value.replace(old_value, new_value)
    # Remove emoji and other non-BMP symbols. Cyrillic/Kazakh letters remain.
    return "".join(ch for ch in value if ord(ch) <= 0xFFFF)



def create_case_pdf(filename: str, text: str, metadata: dict[str, Any] | None = None, language: str = "ru") -> None:
    _register_fonts()
    metadata = metadata or {}
    lang = language if language in TEXTS else "ru"

    font_name = "CaseFont"
    c = canvas.Canvas(filename, pagesize=A4)
    width, height = A4
    margin_x = 40
    margin_top = 40
    max_width = width - margin_x * 2
    y = height - margin_top
    current_font_size = 12

    def line_height(size: int) -> int:
        return int(size * 1.4)

    def set_pdf_font(size: int = 12) -> None:
        nonlocal current_font_size
        current_font_size = size
        c.setFont(font_name, size)

    def ensure_space(min_y: int = 50, size: int | None = None):
        """Create a new page if needed and restore the Unicode font.

        ReportLab resets font state after showPage(). If the font is not set
        again, page 2+ falls back to a non-Cyrillic font and prints black squares.
        """
        nonlocal y
        if y < min_y:
            c.showPage()
            y = height - margin_top
            set_pdf_font(size or current_font_size)

    def draw_wrapped(text_value: str, size: int = 12, bold: bool = False, gap_after: int = 6):
        nonlocal y
        text_value = _clean_pdf_text(str(text_value or ""))
        set_pdf_font(size)
        words = text_value.split()
        if not words:
            ensure_space(size=size)
            y -= line_height(size)
            return

        current = ""
        for word in words:
            test = (current + " " + word).strip()
            if c.stringWidth(test, font_name, size) <= max_width:
                current = test
            else:
                ensure_space(size=size)
                c.drawString(margin_x, y, current)
                y -= line_height(size)
                current = word
        if current:
            ensure_space(size=size)
            c.drawString(margin_x, y, current)
            y -= line_height(size)
        y -= gap_after

    title = t(lang, "pdf_title")
    c.setTitle(title)
    draw_wrapped(title, size=16, gap_after=10)

    meta_pairs = [
        (t(lang, "pdf_generated_at"), metadata.get("generated_at") or format_datetime_local(metadata.get("timestamp") or datetime.now(timezone.utc))),
        (t(lang, "pdf_topic"), metadata.get("topic", "-")),
    ]
    for label, value in meta_pairs:
        draw_wrapped(f"{label}: {value}", size=11, gap_after=2)

    y -= 8
    draw_wrapped(t(lang, "pdf_body"), size=13, gap_after=6)

    set_pdf_font(12)
    text = _clean_pdf_text(text or "")
    for paragraph in text.split("\n"):
        if not paragraph.strip():
            y -= 10
            ensure_space(size=12)
            continue

        words = paragraph.split()
        current = ""
        for word in words:
            test = (current + " " + word).strip()
            if c.stringWidth(test, font_name, 12) <= max_width:
                current = test
            else:
                ensure_space(size=12)
                c.drawString(margin_x, y, current)
                y -= line_height(12)
                current = word
        if current:
            ensure_space(size=12)
            c.drawString(margin_x, y, current)
            y -= line_height(12)
        y -= 4

    c.save()


def create_case_docx(filename: str, text: str, metadata: dict[str, Any] | None = None, language: str = "ru") -> None:
    if Document is None:
        raise RuntimeError("python-docx is not installed")
    metadata = metadata or {}
    lang = language if language in TEXTS else "ru"
    doc = Document()
    doc.add_heading(metadata.get("topic") or t(lang, "pdf_title"), level=1)
    doc.add_paragraph(f"{t(lang, 'pdf_generated_at')}: {metadata.get('generated_at') or format_datetime_local(metadata.get('timestamp') or datetime.now(timezone.utc))}")
    if metadata.get("difficulty"):
        doc.add_paragraph(f"Сложность: {metadata.get('difficulty')}")
    if metadata.get("source"):
        doc.add_paragraph(f"Источник: {metadata.get('source')}")
    doc.add_paragraph("")
    doc.add_heading(t(lang, "pdf_body"), level=2)
    for paragraph in (text or "").split("\n"):
        if paragraph.strip():
            doc.add_paragraph(paragraph.strip())
        else:
            doc.add_paragraph("")
    doc.save(filename)
