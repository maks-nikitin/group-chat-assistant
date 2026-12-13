from collections.abc import Mapping

from chat_assistant.catalog import valid_parameters
from chat_assistant.clients.exchange import Frankfurter
from chat_assistant.clients.http import ServiceError
from chat_assistant.clients.weather import OpenMeteo
from chat_assistant.contracts import ParameterValue, ProcessingResult, ProcessingStatus, Usage


class ApiHandler:
    def __init__(self, weather: OpenMeteo, exchange: Frankfurter) -> None:
        self.weather = weather
        self.exchange = exchange

    async def handle(
        self, operation: str, parameters: Mapping[str, ParameterValue], *,
        remaining_seconds: float,
    ) -> ProcessingResult:
        if operation not in {"weather", "rate"} or not valid_parameters(operation, parameters):
            return ProcessingResult(
                ProcessingStatus.INVALID_RESPONSE, "Некорректные параметры запроса к API.",
                usage=Usage(external_calls=0),
            )
        source = self.weather.source if operation == "weather" else self.exchange.source
        try:
            if operation == "weather":
                city = str(parameters["city"])
                reading = await self.weather.current(city, remaining_seconds)
                timestamp = reading.local_time
                text = (
                    f"{city}, {timestamp:%d.%m.%Y %H:%M} по местному времени. "
                    f"Модельная температура {reading.value} {reading.unit}. Источник — {source}."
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
            return error.result(source)
        return ProcessingResult(
            ProcessingStatus.SUCCESS, text, source, timestamp, Usage(external_calls=1),
        )
