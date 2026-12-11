"""Russian replies produced entirely in the current process."""

from collections.abc import Mapping

from chat_assistant.catalog import CITIES, COMMANDS, CURRENCIES, valid_parameters
from chat_assistant.contracts import (
    ParameterValue,
    ProcessingResult,
    ProcessingStatus,
    RoutingAction,
    RoutingDecision,
    Usage,
)

_COMMAND_LIST = ", ".join(f"/{name}" for name in COMMANDS)
_CITY_LIST = ", ".join(CITIES)
_CURRENCY_LIST = ", ".join(CURRENCIES)
_FAQ = {
    "capabilities": (
        "Я показываю справку и отвечаю на вопросы о боте. Я распознаю просьбы "
        "объяснить явление, составить текст, узнать текущую температуру или "
        "последний справочный курс. Получение внешних ответов появится после "
        "подключения сервисов."
    ),
    "addressing": (
        "В Telegram для обращения предусмотрены команда с именем бота "
        "(/ask@имя_бота и текст вопроса) и прямой ответ на сообщение бота."
    ),
    "privacy": (
        "Для модели разрешён только текст текущего задания. Для погодного "
        "сервиса нужен город, для курса — валютная пара. История переписки "
        "и идентификаторы группы исключены. Внешняя передача требует разрешения."
    ),
    "weather_cities": f"Текущую температуру можно запросить для городов {_CITY_LIST}.",
    "rate_date": (
        "Дата курса — день последней публикации Европейского центрального "
        "банка (ЕЦБ). В выходной это может быть предыдущий рабочий день."
    ),
    "rate_direction": (
        "Первая валюта — базовая, вторая — валюта котировки. "
        "/rate GBP EUR означает количество евро за один британский фунт."
    ),
    "weather_source": (
        "Для температуры выбран источник Open-Meteo. Он предоставляет "
        "модельные данные. Время данных указывается по местному времени города."
    ),
    "context": (
        "Каждое обращение самостоятельно. Повторите цель и параметры в текущем "
        "сообщении, например укажите город вместе с вопросом о температуре."
    ),
    "reply_destination": (
        "В групповом режиме предусмотрен ответ на ваше сообщение в исходной "
        "группе. Если обращение из темы, ответ относится к той же теме."
    ),
}
_HELP = (
    f"Команды: {_COMMAND_LIST}. /help показывает справку, /ask принимает задание, "
    "/weather — город, /rate — исходную и целевую валюты. "
    + _FAQ["addressing"] + " " + _FAQ["privacy"]
)
_MESSAGES = {
    "ambiguous_goal": "Что вы хотите узнать или сделать? Пришлите полный вопрос.",
    "multiple_tasks": "В сообщении несколько задач. Пришлите их по одной.",
    "unknown_command": f"Такая команда не поддерживается. Доступны {_COMMAND_LIST}.",
    "unsupported_operation": "Эта задача пока не поддерживается. См. /help.",
    "privacy": "Для этой задачи нужен внешний сервис, а передача данных запрещена.",
    "budget": "Внешний вызов не укладывается в подтверждённый бюджет запроса.",
    "unavailable": "Подходящий обработчик сейчас недоступен. Попробуйте позже.",
    "deadline": "Выделенного времени недостаточно для обработки запроса.",
}


def local_reply(decision: RoutingDecision) -> str:
    if decision.action == RoutingAction.EXECUTE:
        raise ValueError("Execution requires a handler.")
    if decision.reason_code in {"missing_parameter", "unsupported_parameter"}:
        if decision.request_type == "weather":
            return f"Укажите город ({_CITY_LIST}). Например, /weather Брест."
        if decision.request_type == "rate":
            return f"Укажите пару разных валют ({_CURRENCY_LIST}). Пример: /rate EUR GBP."
        if decision.request_type == "help":
            return "Используйте команду /help без аргументов."
        return "Укажите текст задания после команды /ask."
    return _MESSAGES[decision.reason_code]


class RulesHandler:
    async def handle(
        self,
        operation: str,
        parameters: Mapping[str, ParameterValue],
        *,
        remaining_seconds: float,
    ) -> ProcessingResult:
        usage = Usage(external_calls=0)
        if remaining_seconds <= 0:
            return ProcessingResult(
                ProcessingStatus.TIMEOUT, _MESSAGES["deadline"], usage=usage
            )
        if operation not in {"help", "faq"} or not valid_parameters(
            operation, parameters
        ):
            return ProcessingResult(
                ProcessingStatus.INVALID_RESPONSE, "Некорректные аргументы справки.",
                usage=usage,
            )
        text = _HELP if operation == "help" else _FAQ[str(parameters["topic"])]
        return ProcessingResult(ProcessingStatus.SUCCESS, text, usage=usage)
