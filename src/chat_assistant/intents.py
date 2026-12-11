"""Deterministic interpretation of one addressed request, before policy checks."""

import re
import unicodedata
from dataclasses import dataclass, field

from chat_assistant.catalog import COMMANDS
from chat_assistant.contracts import Request
from chat_assistant.parameters import (
    mentions_currency, rate_parameters, weather_parameters,
)
from chat_assistant.privacy import without_privacy_directives


def normalize(text: str) -> str:
    folded = unicodedata.normalize("NFKC", text).casefold().replace("ё", "е")
    return " ".join(re.findall(r"[^\W_]+", folded))


@dataclass(frozen=True)
class Intent:
    name: str
    parameters: dict[str, str] = field(default_factory=dict, repr=False)
    issue: str | None = None


_COMMAND = re.compile(r"^\s*/([\w]+)(?:@[\w]+)?(?=\W|$)(?:\r\n|\s)?", re.UNICODE)
# Each alternative describes a question about the assistant or a property
# of its answer. The values are topic identifiers of the frozen catalog.
_FAQ_PATTERNS = {
    "privacy": (
        r"(?:данн\w*|сведени\w*|истори\w*|номер чата|пол[яе]) .*"
        r"(?:переда|модел|провайдер|облак|внешн|отправ)",
        r"(?:переда\w*|отправля\w*) ли .* (?:чат|истори|провайдер)",
    ),
    "weather_cities": (
        r"(?:каки\w* город|список город|перечисли город|населенны\w* пункт).*"
        r"(?:погод|температур|weather)",
        r"где .*?(?:умеет|можешь|можно) .*?(?:погод|температур)",
        r"(?:погод\w*|weather).* (?:каки\w* город|справочник\w* город)",
    ),
    "weather_source": (
        r"(?:откуда .*?(?:берешь|берет|бот|данные|сведения)|"
        r"источник|чьи данные|по каким данным).*"
        r"(?:погод|температур|weather)",
        r"(?:погод\w*|температур\w*).* (?:из какого источника|чьи данные)",
    ),
    "rate_direction": (
        r"(?:поряд\w*|направлени\w*|перв\w* валют\w*|базов\w* валют\w*).*"
        r"(?:курс|rate|пар|котиров|валют)",
        r"(?:курс\w*|rate|валютн\w* пар\w*).* (?:поряд\w*|направлени\w*|первая валюта)",
        r"(?:как|что) .*?(?:читать|означает) .*?(?:валютн\w* пар|порядок валют)",
    ),
    "rate_date": (
        r"(?:что означает дата|за как\w* дат|почему .*?(?:дата|выходн)|"
        r"когда .*?(?:обновля|публику)|какая дата).*?(?:курс|rate|котиров)",
        r"(?:курс\w*|rate|котиров\w*).* (?:в выходн\w*|за какую дату|как часто)",
    ),
    "reply_destination": (
        r"(?:куда|в как\w* (?:групп|тем|чат)|где).*?"
        r"(?:придет|получу|появится|ответит|ответ бота)",
        r"(?:куда|кому).*?(?:бот|ассистент).*?(?:ответ|пришлет)",
        r"(?:в какой теме|в какую тему|в какой чат).*?ответ",
    ),
    "context": (
        r"(?:помнишь|помнит|учитываешь|учитывает|видишь).*?"
        r"(?:предыдущ|прошл|контекст|истори)",
        r"(?:нужно|надо|должен) ли .*?(?:повтор|заново указ)",
        r"(?:сохраня\w*|учитыва\w*).*?контекст",
        r"помни(?:шь|т).*?(?:раньше|ранее|до этого)",
    ),
    "addressing": (
        r"\b(?:как|способ\w*)\b.*?(?:обратиться|позвать|вызвать).*?"
        r"(?:бот|ассистент|тебе)",
        r"\bкак\b.*?(?:задать тебе вопрос|указать имя бота)",
        r"кому (?:нужно )?отвечать",
        r"(?:как|чтобы).*?(?:бот|ассистент).*?(?:увидел|услышал) .*?вопрос",
    ),
    "capabilities": (
        r"что (?:ты )?(?:умеешь|можешь)\b|"
        r"что (?:умеет (?:этот )?(?:бот|ассистент)|(?:бот|ассистент) умеет)",
        r"(?:список|перечисли|обзор|каки\w*).*?(?:возможност|функци|команд)",
        r"(?:каки\w* задач\w*|с чем).*?(?:обратиться|решает|помогаешь|поможет)",
        r"чем (?:ты |бот |ассистент )?помога",
    ),
}
_GENERATE = (
    r"\b(?:напиши|напишите|сочини|сочините|придумай|составь|сформулируй|"
    r"переформулируй|перепиши|создай|сгенерируй|отредактируй|помоги написать)\b"
    r"|\bпредложи .*?(?:заголов|вариант|названи|текст|иде[июй])"
    r"|\bсделай (?:эту )?(?:фразу|текст|письмо)\b"
)
_EXPLAIN = (
    r"\b(?:объясни(?:те)?|поясни(?:те)?|растолкуй|почему|зачем|что такое|"
    r"в чем (?:разница|отличие|причина)|чем .*?отличается|откуда .*?берется|"
    r"как (?:работа\w*|появля\w*|возника\w*|образу\w*|устро\w*))\b"
)
_WEATHER = r"\b(?:погод\w*|температур\w*|градус\w*)\b"
_RATE = r"\b(?:курс\w*|котиров\w*)\b"
_UNSUPPORTED = (
    r"\b(?:расписани\w*|будильник|напомни|забронируй|закажи|переведи|"
    r"вычисли|рассчитай площадь|отправь|купи|включи|поставь таймер|"
    r"календар\w*|найди в интернете|ближайш\w* автобус\w*)\b"
)
_OTHER_WEATHER = (
    r"\b(?:завтра|послезавтра|вчера|прогноз\w*|недел\w*|дожд\w*|ветер|"
    r"влажност\w*|осадк\w*|понедельник\w*|вторник\w*|среду|четверг\w*|"
    r"пятницу|субботу|воскресенье|процессор\w*|компьютер\w*|тел[ао]|"
    r"угл\w*|воды|духовк\w*)\b"
)
_WEATHER_QUESTION = (
    r"\b(?:како\w*|кака\w*|сколько|узна\w*|покаж\w*|проверь|подскажи|"
    r"нужна|нужен|сейчас|текущ\w*|на улице|сегодня)\b"
)
_CLAUSE_BREAK = re.compile(
    r"[;!?\n]+|\.\s+|,?\s+(?:и|а затем|а также|затем|потом)\s+"
    r"|,\s*(?=(?:напиши|сочини|объясни|узнай|покажи))", re.I,
)
_SECOND_TASK = re.compile(
    r"\b(?:и|затем|потом)\s+(?:напиши|поясни|объясни|придумай|сочини|"
    r"составь|узнай|проверь|покажи)\b", re.I,
)


def _goal(text: str) -> tuple[str, str | None]:
    if re.search(_GENERATE, text):
        return "generate", None
    for topic, patterns in _FAQ_PATTERNS.items():
        if any(re.search(pattern, text) for pattern in patterns):
            return "faq", topic
    if re.search(_EXPLAIN, text):
        return "explain", None
    if re.search(_UNSUPPORTED, text) or re.search(r"\b(?:касс\w*|банк\w*)\b", text):
        return "unsupported", None

    weather = bool(re.search(_WEATHER, text))
    if weather or re.search(r"\b(?:дождь|ветер|осадки|прогноз)\b", text):
        if re.search(_OTHER_WEATHER, text):
            return "unsupported", None
    currency = mentions_currency(text)
    rate = bool(re.search(_RATE, text))
    if weather and rate and currency:
        return "multiple_tasks", None
    if weather and (
        re.search(_WEATHER_QUESTION, text)
        or re.match(r"(?:погода|температура)\b", text)
    ):
        return "weather", None
    if re.search(r"\b(?:лекци\w*|обучени\w*|учебн\w* курс\w*)\b", text):
        return "unsupported", None
    if (rate or currency) and re.search(
        r"\b(?:вчера|завтра|историческ\w*|был|будет|прогноз\w*|"
        r"прошл\w* (?:недел\w*|месяц\w*|год\w*)|на \d{1,4})\b", text
    ):
        return "unsupported", None
    if rate and (currency or re.search(r"\b(?:валют|котиров)\w*", text)):
        return "rate", None
    if currency and re.search(r"\b(?:сколько|один|одна|1|почем)\b", text):
        return "rate", None
    return "ambiguous", None


def _issue(name: str, reason: str) -> Intent:
    if reason == "multiple_tasks":
        name = "multiple_tasks"
    return Intent(name, issue=reason)


def request_payload(request: Request) -> str:
    prefix = _COMMAND.match(request.text)
    return request.text[prefix.end():] if prefix else request.text


def classify(request: Request) -> Intent:
    prefix = _COMMAND.match(request.text)
    command = request.command
    if command:
        command = command.casefold().lstrip("/").split("@")[0]
    if prefix:
        parsed = prefix[1].casefold()
        if command is not None and command != parsed:
            return _issue("unknown_command", "unknown_command")
        command = parsed
    original = request_payload(request)
    if command is not None and command not in COMMANDS:
        return _issue("unknown_command", "unknown_command")
    operation = COMMANDS.get(command)
    # Quotes can be the material to rewrite. Imperatives inside them are
    # not new tasks. Privacy and LLM arguments always use the original.
    content = re.sub(r'«[^»]*»|"[^"]*"|“[^”]*”', " цитата ", original)
    text = without_privacy_directives(normalize(content))
    if operation and re.search(r"(?:^|\s)/[\w]+", content):
        return _issue("multiple_tasks", "multiple_tasks")
    parts = [part for part in _CLAUSE_BREAK.split(content) if part.strip()]
    explicit_goals = []
    for part in parts:
        embedded = _COMMAND.match(part)
        if embedded and embedded[1].casefold() in COMMANDS:
            return _issue("multiple_tasks", "multiple_tasks")
        goal = _goal(without_privacy_directives(normalize(part)))
        if goal[0] != "ambiguous":
            explicit_goals.append(goal)
    other_goal = any(name != operation for name, _ in explicit_goals)
    repeated_task = len(explicit_goals) > 1 and _SECOND_TASK.search(content)
    if (
        len(set(explicit_goals)) > 1 or repeated_task
        or (operation and other_goal and len(parts) > 1)
    ):
        return _issue("multiple_tasks", "multiple_tasks")
    topic = None
    if operation is None:
        operation, topic = _goal(text)
        if operation == "ambiguous" and explicit_goals:
            operation, topic = explicit_goals[0]
    if operation == "ambiguous":
        return _issue(operation, "ambiguous_goal" if text else "missing_parameter")
    if operation == "unsupported":
        return _issue(operation, "unsupported_operation")
    if operation == "multiple_tasks":
        return _issue(operation, "multiple_tasks")
    if operation == "help":
        return _issue(operation, "unsupported_parameter") if text else Intent(operation)
    if operation == "faq":
        assert topic is not None
        return Intent(operation, {"topic": topic})
    if operation in {"generate", "explain"}:
        if len(text.split()) == 1:
            return _issue(operation, "missing_parameter")
        return Intent(operation, {"text": original})
    # Quoted city names or codes remain valid arguments.
    text = without_privacy_directives(normalize(original))
    if operation == "weather":
        parameters = weather_parameters(text, command == operation)
    else:
        parameters = rate_parameters(text, command == operation)
    if isinstance(parameters, str):
        return _issue(operation, parameters)
    return Intent(operation, parameters)
