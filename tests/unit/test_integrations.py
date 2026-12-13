import asyncio
from decimal import Decimal

import httpx
import pytest

from chat_assistant.clients.exchange import Frankfurter
from chat_assistant.clients.http import JsonClient
from chat_assistant.clients.llm import OpenRouter
from chat_assistant.clients.weather import OpenMeteo
from chat_assistant.contracts import ProcessingResult, Usage
from chat_assistant.handlers.api import ApiHandler
from chat_assistant.handlers.llm import LLMHandler
from chat_assistant.settings import FREE_MODEL, OPENROUTER_URL, Settings

CHOICES = [{"message": {"content": "Ответ"}}]


def handle(
    op: str, params: dict, content: object, *, seconds: float = 1,
) -> tuple[ProcessingResult, list[httpx.Request]]:
    calls = []

    async def run() -> ProcessingResult:
        def respond(request: httpx.Request) -> httpx.Response:
            calls.append(request)
            if isinstance(content, bytes):
                return httpx.Response(200, content=content)
            return httpx.Response(200, json=content)

        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            http = JsonClient(client, 2)
            if op in {"generate", "explain", "help"}:
                settings = Settings(_env_file=None, llm_enabled=True, llm_api_key="test",
                                    llm_base_url=OPENROUTER_URL, llm_model=FREE_MODEL)
                handler = LLMHandler(OpenRouter(http, settings))
            else:
                handler = ApiHandler(OpenMeteo(http), Frankfurter(http))
            return await handler.handle(op, params, remaining_seconds=seconds)

    return asyncio.run(run()), calls


@pytest.mark.parametrize(("op", "params", "payload"), [
    ("weather", {"city": "Брест"}, {}),
    ("weather", {"city": "Брест"}, {"current_units": [], "current": None}),
    ("weather", {"city": "Брест"}, {"current_units": {"temperature_2m": "°C"},
     "current": {"temperature_2m": None, "time": "2020-12-12T10:00"},
     "timezone": "Europe/Minsk", "utc_offset_seconds": 10800}),
    ("rate", {"base": "EUR", "quote": "USD"}, {"base": "USD", "quote": "EUR", "rate": 2}),
    ("rate", {"base": "EUR", "quote": "USD"}, {"base": "EUR", "quote": "USD", "rate": 0}),
    ("rate", {"base": "EUR", "quote": "USD"}, {"base": "EUR", "quote": "USD", "rate": 1, "date": "x"}),
    ("explain", {"text": "Почему?"}, b""),
    ("explain", {"text": "Почему?"}, b"<html>invalid</html>"),
    ("explain", {"text": "Почему?"}, []),
    ("explain", {"text": "Почему?"}, {"choices": []}),
    ("explain", {"text": "Почему?"}, {"model": FREE_MODEL, "choices": [{"message": {"content": " "}}]}),
    ("generate", {"text": "Напиши"}, {"model": FREE_MODEL, "choices": CHOICES, "usage": {"cost": True}}),
    ("generate", {"text": "Напиши"}, {"model": FREE_MODEL, "choices": CHOICES, "usage": {"prompt_tokens": -1}}),
])
def test_malformed_success(op: str, params: dict, payload: object) -> None:
    result, calls = handle(op, params, payload)
    assert result.status == "invalid_response" and len(calls) == 1
    assert result.usage == Usage(external_calls=1)


@pytest.mark.parametrize(("stats", "expected"), [
    ({}, Usage(1)), ({"usage": None}, Usage(1)),
    ({"usage": {"prompt_tokens": 0}}, Usage(1, input_tokens=0)),
    ({"usage": {"cost": 0.001}}, Usage(1, cost_amount=Decimal("0.001"), currency="USD", cost_basis="provider")),
])
def test_usage_is_independently_optional(stats: dict, expected: Usage) -> None:
    result, _ = handle("explain", {"text": "Почему?"}, {"model": FREE_MODEL, "choices": CHOICES} | stats)
    assert result.status == "success" and result.usage == expected


def test_empty_completion_preserves_reported_spend() -> None:
    result, _ = handle("explain", {"text": "Почему?"}, {"model": FREE_MODEL, "choices": [],
                                                        "usage": {"completion_tokens": 512, "cost": 0}})
    assert result.status == "invalid_response" and result.usage.output_tokens == 512
    assert result.usage.cost_amount == Decimal(0)


@pytest.mark.parametrize(("op", "params"), [
    ("rate", {"base": "../anywhere", "quote": "GBP"}), ("weather", {"city": "https://example.org"}),
    ("weather", {"city": "Минск", "group_id": 7}), ("explain", {"text": " ", "extra": "value"}),
    ("help", {}), ("unknown", {}),
])
def test_handlers_reject_outside_catalog_before_transport(op: str, params: dict) -> None:
    result, calls = handle(op, params, {})
    assert not calls and result.status == "invalid_response" and result.usage.external_calls == 0


@pytest.mark.parametrize(("op", "params"), [("explain", {"text": "Эхо?"}), ("weather", {"city": "Минск"})])
def test_expired_before_call(op: str, params: dict) -> None:
    result, calls = handle(op, params, {}, seconds=0)
    assert not calls and result.status == "timeout" and result.usage.external_calls == 0


def test_quota_error_inside_completion() -> None:
    result, calls = handle("explain", {"text": "Эхо?"}, {"error": {"code": 429}})
    assert len(calls) == 1 and result.status == "rate_limited"


def test_llm_handler_rechecks_privacy_before_calling_provider() -> None:
    result, calls = handle("generate", {"text": "Составь текст: chat_id=1234"}, {})
    assert not calls and result.status == "access_denied"
