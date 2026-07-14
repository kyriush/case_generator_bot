import os
import asyncio
import random
from datetime import datetime
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv
from google import genai
from google.genai import types


BASE_DIR = Path(__file__).resolve().parents[1]
load_dotenv(BASE_DIR / ".env")


class AIServiceError(Exception):
    def __init__(self, message: str, status_code: Optional[int] = None):
        super().__init__(message)
        self.status_code = status_code


def _get_api_key() -> str | None:
    return os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")


def _get_model() -> str:
    return os.getenv("GEMINI_MODEL", "gemini-3-flash-preview")


POPULAR_CONTEXTS = {
    "ru": """
Подходящие учебные форматы:
- практический учебный кейс;
- мини-проект;
- аналитическое задание;
- задание на проектирование;
- задание на объяснение и обоснование решения.
""",
    "en": """
Suitable educational formats:
- practical learning case;
- mini project;
- analytical assignment;
- design assignment;
- explanation and justification task.
""",
    "kk": """
Қолайлы оқу форматтары:
- практикалық оқу кейсі;
- шағын жоба;
- аналитикалық тапсырма;
- жобалау тапсырмасы;
- шешімді түсіндіру және негіздеу тапсырмасы.
""",
}


ANTI_ABSTRACT_RULES = {
    "ru": """
Очень важно:
- создавай задание строго по тексту или файлу пользователя;
- не требуй выбирать специальность или тип задания;
- если исходный материал большой, выдели главную учебную тему;
- если пользователь отправил код, сделай кейс на анализ, доработку, тестирование или объяснение этого кода;
- если пользователь отправил теорию, сделай кейс на применение материала, анализ или самостоятельное решение;
- не придумывай длинную художественную историю;
- не предлагай несколько заданий сразу.
""",
    "en": """
Very important:
- create the task strictly from the user's text or file;
- do not require a major or task type choice;
- if the source material is large, extract the main learning topic;
- if the user sends code, create a case about analysis, improvement, testing or explanation of that code;
- if the user sends theory, create a case about applying, analysing or solving based on the material;
- do not invent a long fictional story;
- do not generate several tasks at once.
""",
    "kk": """
Өте маңызды:
- тапсырманы пайдаланушының мәтіні немесе файлы бойынша жаса;
- мамандық немесе тапсырма түрін таңдауды талап етпе;
- материал үлкен болса, негізгі оқу тақырыбын бөліп ал;
- пайдаланушы код жіберсе, кодты талдау, жақсарту, тестілеу немесе түсіндіруге арналған кейс жаса;
- теория жіберілсе, материалды қолдану, талдау немесе шешуге арналған кейс жаса;
- ұзақ көркем оқиға ойлап таппа;
- бірден бірнеше тапсырма ұсынба.
""",
}


def _get_client() -> "genai.Client":
    api_key = _get_api_key()
    if not api_key:
        raise AIServiceError(
            "GEMINI_API_KEY is not set. Add GEMINI_API_KEY to your .env file.",
            None,
        )

    return genai.Client(
        api_key=api_key,
        http_options=types.HttpOptions(
            client_args={
                "trust_env": False,
                "timeout": 20.0,
            }
        ),
    )


def _contexts(language: str) -> str:
    return POPULAR_CONTEXTS.get(language) or POPULAR_CONTEXTS["ru"]


def _anti_abstract(language: str) -> str:
    return ANTI_ABSTRACT_RULES.get(language) or ANTI_ABSTRACT_RULES["ru"]


CASE_VARIATION_ANGLES = {
    "ru": [
        "аудит и поиск ошибок",
        "практическое применение теории",
        "проектирование решения",
        "сравнение альтернатив",
        "доработка готового решения",
        "анализ рисков и ограничений",
        "проверка понимания через проблемную ситуацию",
        "мини-проект с конкретным результатом",
    ],
    "en": [
        "audit and error finding",
        "practical application of theory",
        "solution design",
        "comparison of alternatives",
        "improvement of an existing solution",
        "risk and limitation analysis",
        "comprehension check through a problem situation",
        "mini project with a concrete result",
    ],
    "kk": [
        "аудит және қателерді табу",
        "теорияны практикалық қолдану",
        "шешімді жобалау",
        "баламаларды салыстыру",
        "дайын шешімді жақсарту",
        "тәуекелдер мен шектеулерді талдау",
        "проблемалық жағдай арқылы түсінуді тексеру",
        "нақты нәтижесі бар шағын жоба",
    ],
}


def _variation_instruction(language: str) -> str:
    lang = language if language in CASE_VARIATION_ANGLES else "ru"
    angles = CASE_VARIATION_ANGLES[lang]
    selected = random.sample(angles, k=min(3, len(angles)))
    seed = datetime.now().strftime("%Y%m%d%H%M%S") + f"-{random.randint(1000, 9999)}"

    if lang == "ru":
        return f"""
Вариативность генерации:
- даже если пользователь отправляет один и тот же файл повторно, не повторяй прошлый самый очевидный сценарий;
- выбери новый ракурс кейса из этих вариантов: {", ".join(selected)};
- измени учебную ситуацию, роль студента, формулировку задания и критерии оценки;
- не меняй смысл исходного материала, но сделай другой учебный сценарий;
- внутренний код варианта: {seed}.
""".strip()

    if lang == "kk":
        return f"""
Генерация вариативтілігі:
- пайдаланушы бір файлды қайта жіберсе де, бұрынғы ең айқын сценарийді қайталама;
- кейс үшін мына ракурстардың бірін таңда: {", ".join(selected)};
- оқу жағдайын, студент рөлін, тапсырма тұжырымын және бағалау критерийлерін өзгерт;
- бастапқы материалдың мағынасын өзгертпе, бірақ басқа оқу сценарийін жаса;
- ішкі нұсқа коды: {seed}.
""".strip()

    return f"""
Generation variety:
- even if the user sends the same file again, do not repeat the most obvious previous scenario;
- choose a new case angle from these options: {", ".join(selected)};
- change the learning situation, student role, task wording and assessment criteria;
- keep the meaning of the source material, but create a different learning scenario;
- internal variant code: {seed}.
""".strip()




def _build_case_prompt(source_text: str, language: str = "ru", difficulty: str = "medium") -> str:
    contexts = _contexts(language)
    anti_abstract = _anti_abstract(language)
    difficulty_map = {
        "easy": "лёгкий: больше подсказок, проще формулировки",
        "medium": "средний: стандартная учебная сложность",
        "hard": "сложный: больше самостоятельного анализа и требований",
    }
    difficulty_text = difficulty_map.get(difficulty, difficulty_map["medium"])
    variation = _variation_instruction(language)

    if language == "ru":
        return f"""
Ты — интеллектуальная система, которая создаёт учебные кейсы для студентов.

Сгенерируй ОДИН учебный кейс на русском языке по материалу пользователя.

Материал пользователя:
--------------------
{source_text}
--------------------

{contexts}

{anti_abstract}

{variation}

Дополнительные правила:
- кейс должен быть современным, понятным и полезным для студента;
- не упоминай специальность и тип задания как обязательные поля;
- сам определи, что лучше сделать по материалу: анализ, практическую задачу, проектирование, доработку, объяснение или проверку понимания;
- формулируй так, чтобы студент мог выполнить кейс самостоятельно;
- не пиши вступление от себя;
- не добавляй ссылки на localhost или внутренние адреса;
- уровень сложности: {difficulty_text};
- обязательно включи раздел «Подсказка для студента»;
- подсказка должна быть ОДНИМ маленьким намёком к решению задачи;
- не раскрывай готовый ответ и не перечисляй все шаги решения.

Строгий формат ответа:
1. Название кейса
2. Краткое описание
3. Исходные данные
4. Что нужно сделать
5. Ожидаемый результат
6. Критерии оценки
7. Подсказка для студента
""".strip()

    if language == "kk":
        return f"""
Сен студенттерге арналған оқу кейстерін жасайтын интеллектуалды жүйесің.

Пайдаланушы материалы бойынша қазақ тілінде БІР оқу кейсін құр.

Пайдаланушы материалы:
--------------------
{source_text}
--------------------

{contexts}

{anti_abstract}

{variation}

Қосымша ережелер:
- кейс студентке заманауи, түсінікті және пайдалы болсын;
- мамандық пен тапсырма түрін міндетті өріс ретінде көрсетпе;
- материалға қарай ең қолайлы форматты өзің таңда: талдау, практикалық жұмыс, жобалау, толықтыру, түсіндіру немесе түсінуді тексеру;
- студент оны өз бетінше орындай алатындай нақты жаз;
- өз атыңнан кіріспе жазба;
- localhost немесе ішкі адрестерге сілтеме қоспа;
- қиындық деңгейі: {difficulty_text};
- міндетті түрде «Студентке арналған кеңес» бөлімін қос;
- кеңес тапсырманы шешуге арналған БІР шағын ишара ғана болсын;
- дайын жауапты және барлық қадамды толық ашпа.

Жауаптың қатаң құрылымы:
1. Кейстің атауы
2. Қысқаша сипаттама
3. Бастапқы деректер
4. Не істеу керек
5. Күтілетін нәтиже
6. Бағалау критерийлері
7. Студентке арналған кеңес
""".strip()

    return f"""
You are an intelligent system that creates learning cases for students.

Generate ONE learning case in English based on the user's material.

User material:
--------------------
{source_text}
--------------------

{contexts}

{anti_abstract}

{variation}

Additional rules:
- the case must be modern, clear and useful for a student;
- do not mention major or task type as required fields;
- choose the best format yourself based on the material: analysis, practice, design, improvement, explanation or comprehension check;
- make the task possible for a student to complete independently;
- do not write introductory text from yourself;
- do not add localhost or internal links;
- difficulty level: {difficulty_text};
- include a “Student hint” section;
- the hint must be ONE small nudge toward solving the task;
- do not reveal the final answer and do not list all solution steps.

Strict output format:
1. Case title
2. Short description
3. Source data
4. What needs to be done
5. Expected result
6. Assessment criteria
7. Student hint
""".strip()


def _build_evaluation_prompt(
    case_text: str,
    solution: str,
    language: str = "ru",
) -> str:
    if language == "ru":
        return f"""
Ты — преподаватель IT-дисциплин.

Тебе дано учебное задание и решение студента.
Оцени решение доброжелательно, ясно и по существу.
Если решение частично верное, обязательно укажи, что получилось правильно.
Если решение слабое или неполное, объясни, как именно его улучшить.

Формат ответа:
1. Краткая оценка
2. Что получилось хорошо
3. Что нужно исправить или дополнить
4. 3 конкретные рекомендации по улучшению

Текст задания:
--------------------
{case_text}
--------------------

Решение студента:
--------------------
{solution}
--------------------
""".strip()

    if language == "kk":
        return f"""
Сен IT пәндерінің оқытушысысың.

Саған оқу тапсырмасы және студенттің шешімі берілген.
Шешімді түсінікті, сабырлы және әділ бағала.
Егер шешім жартылай дұрыс болса, дұрыс шыққан тұстарын міндетті түрде көрсет.
Егер шешім әлсіз немесе толық емес болса, оны қалай жақсартуға болатынын нақты түсіндір.

Жауап форматы:
1. Қысқаша бағалау
2. Жақсы шыққан тұстар
3. Нені түзету немесе толықтыру керек
4. Жақсарту үшін 3 нақты ұсыныс

Тапсырма мәтіні:
--------------------
{case_text}
--------------------

Студент шешімі:
--------------------
{solution}
--------------------
""".strip()

    return f"""
You are an IT teacher.

You are given an educational task and a student's solution.
Evaluate it clearly, fairly and supportively.
If the solution is partially correct, explicitly mention what is done well.
If it is weak or incomplete, explain exactly how to improve it.

Answer format:
1. Short evaluation
2. What is done well
3. What needs correction or completion
4. 3 concrete recommendations for improvement

Task text:
--------------------
{case_text}
--------------------

Student solution:
--------------------
{solution}
--------------------
""".strip()


async def _call_gemini(prompt: str) -> str:
    client = _get_client()
    loop = asyncio.get_running_loop()

    try:
        def _do_call():
            return client.models.generate_content(
                model=_get_model(),
                contents=prompt,
                config=types.GenerateContentConfig(
                    temperature=0.9,
                    top_p=0.95,
                ),
            )

        response = await loop.run_in_executor(None, _do_call)

        text = getattr(response, "text", None)
        if not text:
            text = str(response)

        return text

    except Exception as e:
        status_code: Optional[int] = None
        msg = str(e)
        lower_msg = msg.lower()

        if "11001" in msg or "getaddrinfo failed" in lower_msg:
            raise AIServiceError(
                "Не удалось подключиться к Gemini API. Проверь интернет, DNS, VPN или блокировку доступа к Google.",
                503,
            ) from e

        code = getattr(e, "code", None) or getattr(e, "status", None)
        if isinstance(code, int):
            status_code = code
        elif "402" in msg:
            status_code = 402
        elif "429" in msg:
            status_code = 429
        elif "timeout" in lower_msg:
            status_code = 408

        raise AIServiceError(msg, status_code=status_code) from e


async def generate_case(
    source_text: str,
    language: str = "ru",
    difficulty: str = "medium",
) -> str:
    prompt = _build_case_prompt(source_text, language=language, difficulty=difficulty)
    return await _call_gemini(prompt)


async def evaluate_solution(
    case_text: str,
    solution: str,
    language: str = "ru",
) -> str:
    prompt = _build_evaluation_prompt(
        case_text,
        solution,
        language=language,
    )
    return await _call_gemini(prompt)