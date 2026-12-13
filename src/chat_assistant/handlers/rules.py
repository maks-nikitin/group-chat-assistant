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
        "Я показываю справку и отвечаю на вопросы о боте. С разрешения на внешнюю передачу "
        "я могу объяснить явление, составить текст, узнать текущую модельную "
        "температуру, курс валют или сделать перевод, если сервис доступен."
    ),
    "addressing": (
        "В Telegram для обращения предусмотрены команда с именем бота "
        "(/ask@имя_бота и текст вопроса) и прямой ответ на сообщение бота."
    ),
    "privacy": (
        "Для модели разрешён только текст текущего задания. Для погодного "
        "сервиса нужен город, для курса — валюта, для перевода — переводимый текст. История переписки "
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
_CHAT_FAQ = {
    "capabilities": (
        "Спроси меня о чём-нибудь, попроси объяснить тему, придумать текст или "
        "перевести фразу. Ещё я могу проверить температуру и курс валют. "
        "Например: «@{username}, переведи на английский: доброе утро»."
    ),
    "addressing": (
        "Упомяни меня в группе и задай вопрос своими словами: "
        "«@{username}, какая погода в Гомеле?» Можно также ответить прямо на моё сообщение."
    ),
    "privacy": (
        "Справку я даю прямо в чате. Если внешние запросы разрешены, для погоды "
        "я отправлю название города и затем координаты, для курса — валюты, "
        "для перевода — фразу и языки, а модели — текущее задание. "
        "История переписки и идентификаторы группы остаются в чате."
    ),
    "weather_cities": (
        "Спроси про любой город, например «@{username}, сколько градусов в Лиде?» "
        "Я поищу название в Open-Meteo. Если найти город не удастся, попрошу уточнить."
    ),
    "rate_date": (
        "Я указываю дату публикации рядом с курсом. Для курса к белорусскому рублю "
        "беру данные Нацбанка Беларуси, для пары вроде EUR/USD — ЕЦБ. "
        "В выходной последняя публикация может быть за предыдущий рабочий день."
    ),
    "rate_direction": (
        "Спроси «Сколько евро за один фунт?» — я покажу, сколько евро приходится "
        "на один британский фунт. Для курса к белорусскому рублю спроси "
        "«Какой курс доллара к рублю?»."
    ),
    "weather_source": (
        "Я нахожу город по названию в Open-Meteo и запрашиваю модельную "
        "температуру для его координат. Рядом показываю местное время этих данных."
    ),
    "context": (
        "Я вижу только текущее обращение. Укажи в нём, что хочешь узнать: "
        "например, «@{username}, какая сейчас температура в Токио?»."
    ),
    "reply_destination": (
        "Я отвечу на твоё сообщение в той же группе. Если напишешь из темы, "
        "ответ появится там же."
    ),
}
_CHAT_HELP = (
    "Упомяни меня и спроси своими словами. Например:\n"
    "«@{username}, какая погода в Гомеле?»\n"
    "«@{username}, переведи на английский: доброе утро»\n"
    "«@{username}, почему появляется радуга?»\n\n"
    "Можно также ответить прямо на моё сообщение. "
    "Если удобнее, есть команды: " + _COMMAND_LIST + ".\n\n" + _CHAT_FAQ["privacy"]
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


def local_reply(decision: RoutingDecision, *, hybrid: bool = False) -> str:
    if decision.action == RoutingAction.EXECUTE:
        raise ValueError("Execution requires a handler.")
    if decision.reason_code in {"missing_parameter", "unsupported_parameter"}:
        if decision.request_type == "weather":
            if hybrid:
                return "В каком городе? Спроси, например, «Какая погода в Гомеле?»."
            return f"Укажите город ({_CITY_LIST}). Например, /weather Брест."
        if decision.request_type == "rate":
            return f"Укажите пару разных валют ({_CURRENCY_LIST}). Пример: /rate EUR GBP."
        if decision.request_type == "help":
            return "Используйте команду /help без аргументов."
        return "Укажите текст задания после команды /ask."
    return _MESSAGES[decision.reason_code]


class RulesHandler:
    def __init__(self, *, hybrid: bool = False, username: str = "имя_бота") -> None:
        self.help = _CHAT_HELP.format(username=username) if hybrid else _HELP
        self.faq = (
            {key: text.format(username=username) for key, text in _CHAT_FAQ.items()}
            if hybrid else _FAQ
        )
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
        if operation not in {"help", "faq", "greet"} or not valid_parameters(
            operation, parameters
        ):
            return ProcessingResult(
                ProcessingStatus.INVALID_RESPONSE, "Некорректные аргументы справки.",
                usage=usage,
            )
        if operation == "greet":
            text = "Привет! Что хочешь узнать?"
        else:
            text = self.help if operation == "help" else self.faq[str(parameters["topic"])]
        return ProcessingResult(ProcessingStatus.SUCCESS, text, usage=usage)
