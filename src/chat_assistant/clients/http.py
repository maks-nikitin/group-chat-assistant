"""One HTTP attempt, a bounded wait and safe errors shared by the integrations."""

import asyncio
from collections.abc import Callable
from decimal import Decimal
from typing import Any

import httpx

from chat_assistant.contracts import ProcessingResult, ProcessingStatus, Usage

_MESSAGES = {
    ProcessingStatus.ACCESS_DENIED: "Доступ к внешнему сервису запрещён.",
    ProcessingStatus.UNAVAILABLE: "Внешний сервис сейчас недоступен.",
    ProcessingStatus.RATE_LIMITED: "Сервис ограничил частоту запросов. Попробуйте позже.",
    ProcessingStatus.TIMEOUT: "Время ожидания ответа истекло.",
    ProcessingStatus.INVALID_RESPONSE: "Сервис вернул ответ неожиданного формата.",
}
_HTTP_STATUS = {
    400: ProcessingStatus.INVALID_RESPONSE,
    401: ProcessingStatus.ACCESS_DENIED,
    403: ProcessingStatus.ACCESS_DENIED,
    408: ProcessingStatus.TIMEOUT,
    429: ProcessingStatus.RATE_LIMITED,
    504: ProcessingStatus.TIMEOUT,
}


class ServiceError(Exception):
    def __init__(self, status: ProcessingStatus, usage: Usage | None = None) -> None:
        super().__init__(status.value)
        self.status = status
        self.usage = usage if usage is not None else Usage(external_calls=1)

    @classmethod
    def from_status(cls, code: int, usage: Usage | None = None) -> "ServiceError":
        return cls(_HTTP_STATUS.get(code, ProcessingStatus.UNAVAILABLE), usage)

    def result(self, source: str) -> ProcessingResult:
        return ProcessingResult(self.status, _MESSAGES[self.status], source, usage=self.usage)


def number(value: object) -> Decimal:
    if type(value) not in (int, Decimal):
        raise ValueError("Expected a JSON number.")
    result = Decimal(value)
    if not result.is_finite():
        raise ValueError("Expected a finite number.")
    return result


class JsonClient:
    def __init__(self, client: httpx.AsyncClient, network_timeout: float) -> None:
        self.client = client
        self.network_timeout = network_timeout

    async def fetch[T](
        self, method: str, url: str, parse: Callable[[dict[str, Any]], T],
        seconds: float, *, params: dict[str, str] | None = None,
        body: dict | None = None, headers: dict[str, str] | None = None,
    ) -> T:
        if seconds <= 0:
            raise ServiceError(ProcessingStatus.TIMEOUT, Usage(external_calls=0))
        timeout = httpx.Timeout(min(self.network_timeout, seconds))
        # Build a fresh request so a shared pool never forwards session cookies.
        request = httpx.Request(
            method, url, params=params, json=body, headers=headers,
            extensions={"timeout": timeout.as_dict()},
        )
        try:
            async with asyncio.timeout(seconds):
                response = await self.client.send(request, auth=None, follow_redirects=False)
        except (TimeoutError, httpx.TimeoutException):
            raise ServiceError(ProcessingStatus.TIMEOUT) from None
        except httpx.RequestError:
            raise ServiceError(ProcessingStatus.UNAVAILABLE) from None
        if not response.is_success:
            raise ServiceError.from_status(response.status_code)
        try:
            data = response.json(parse_float=Decimal)
            if not isinstance(data, dict):
                raise ValueError("Expected a JSON object.")
            return parse(data)
        except (ValueError, KeyError, TypeError, IndexError, ArithmeticError, RecursionError):
            raise ServiceError(ProcessingStatus.INVALID_RESPONSE) from None
