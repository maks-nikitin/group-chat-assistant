from collections.abc import Mapping
from time import monotonic

from chat_assistant.catalog import valid_parameters
from chat_assistant.clients.exchange import Frankfurter
from chat_assistant.clients.http import ServiceError
from chat_assistant.clients.translate import MyMemory
from chat_assistant.clients.weather import OpenMeteo
from chat_assistant.contracts import ParameterValue, ProcessingResult, ProcessingStatus, Usage


class ApiHandler:
    def __init__(self, weather: OpenMeteo, exchange: Frankfurter,
                 translator: MyMemory | None = None, *, geocode: bool = False) -> None:
        self.geocode = geocode
        self.weather = weather
        self.exchange = exchange
        self.translator = translator

    async def handle(
        self, operation: str, parameters: Mapping[str, ParameterValue], *,
        remaining_seconds: float,
    ) -> ProcessingResult:
        if operation not in {"weather", "rate", "byn_rate", "translate"} or not valid_parameters(operation, parameters, geocode=self.geocode):
            return ProcessingResult(
                ProcessingStatus.INVALID_RESPONSE, "Некорректные параметры запроса к API.",
                usage=Usage(external_calls=0),
            )
        if operation == "translate":
            if self.translator is None:
                return ProcessingResult(
                    ProcessingStatus.UNAVAILABLE, "Перевод сейчас недоступен.",
                    usage=Usage(external_calls=0),
                )
            try:
                translated = await self.translator.translate(
                    str(parameters["text"]), str(parameters["target"]), remaining_seconds,
                )
            except ServiceError as error:
                return error.result(self.translator.source)
            return ProcessingResult(
                ProcessingStatus.SUCCESS, f"{translated}\n\nПеревод — {self.translator.source}.",
                self.translator.source, usage=Usage(external_calls=1),
            )
        source = self.weather.source if operation == "weather" else self.exchange.source
        completed_calls = 0
        try:
            if operation == "weather":
                city = str(parameters["city"])
                if self.geocode:
                    deadline = monotonic() + remaining_seconds
                    place = await self.weather.find(city, remaining_seconds)
                    completed_calls = 1
                    if place is None:
                        return ProcessingResult(
                            ProcessingStatus.NEEDS_CLARIFICATION,
                            f"Не нашёл город «{city}». Как он пишется? "
                            "Попробуй спросить ещё раз, например «Какая погода в Лиде?»",
                            source, usage=Usage(external_calls=1),
                        )
                    city = place.name
                    reading = await self.weather.current_at(place, deadline - monotonic())
                else:
                    reading = await self.weather.current(city, remaining_seconds)
                timestamp = reading.local_time
                text = (
                    f"{city}, {timestamp:%d.%m.%Y %H:%M} по местному времени. "
                    f"Модельная температура {reading.value} {reading.unit}. Источник — {source}."
                )
            elif operation == "byn_rate":
                rate = await self.exchange.byn(str(parameters["currency"]), remaining_seconds)
                source = "Нацбанк РБ (Frankfurter)"
                timestamp = rate.publication
                text = (
                    f"Официальный курс на {timestamp:%d.%m.%Y}: 1 {rate.base} = "
                    f"{rate.value} BYN. Источник — {source}."
                )
            else:
                rate = await self.exchange.latest(
                    str(parameters["base"]), str(parameters["quote"]), remaining_seconds,
                )
                timestamp = rate.publication
                text = (
                    f"Справочный курс {source} за {timestamp:%d.%m.%Y}. "
                    f"1 {rate.base} = {rate.value} {rate.quote}."
                )
        except ServiceError as error:
            if completed_calls:
                failed_calls = error.usage.external_calls
                usage = Usage(external_calls=(
                    None if failed_calls is None else completed_calls + failed_calls
                ))
                return ServiceError(error.status, usage).result(source)
            return error.result(source)
        return ProcessingResult(
            ProcessingStatus.SUCCESS, text, source, timestamp, Usage(external_calls=completed_calls + 1),
        )
