import asyncio
from collections.abc import Callable

import httpx
import pytest

from chat_assistant.contracts import Request, RequestPolicy
from chat_assistant.hybrid import HybridRouter
from chat_assistant.service import Outcome, build_service
from chat_assistant.settings import Settings

EXTERNAL = RequestPolicy(allow_external=True)


def run_service(
    text: str, respond: Callable[[httpx.Request], httpx.Response],
    policy: RequestPolicy = EXTERNAL,
) -> Outcome:
    async def run() -> Outcome:
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            service = build_service(Settings(_env_file=None), client,
                                    hybrid=True, bot_username="WeatherFriendBot")
            return await service.process(Request(text, policy=policy))

    return asyncio.run(run())


@pytest.mark.parametrize(("query", "city"), [
    ("Какая сейчас погода в Гомеле?", "Гомель"),
    ("А сколько градусов в Лиде?", "Лида"),
    ("В Нижнем Новгороде какая температура?", "Нижний Новгород"),
    ("Что там на улице в Минске, холодно?", "Минск"),
    ("Сколько градусов в Нью-Йорке?", "Нью-Йорк"),
    ("Погода для Витебска", "Витебск"),
    ("/weather São Paulo", "São Paulo"),
    ("/ask Какая погода в Лиде сегодня?", "Лида"),
])
def test_city_only_in_decision(query: str, city: str) -> None:
    decision = HybridRouter().decide(Request(query, policy=EXTERNAL))
    assert decision.operation == "weather"
    assert decision.parameters == {"city": city}


@pytest.mark.parametrize("query", ["Какая сейчас погода?", "/weather", "Какая погода в моём городе?"])
def test_missing_city_asks_locally(query: str) -> None:
    outcome = run_service(query, pytest.fail)
    assert outcome.decision.action == "clarify"
    assert "В каком городе?" in outcome.text


@pytest.mark.parametrize("city", ["Гродно", "Токио"])
def test_timezone_and_coordinates_come_from_geocoding(city: str) -> None:
    # Even the four cities of the baseline must go through the lookup in hybrid mode.
    calls = []
    def respond(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.host)
        if len(calls) == 1:
            assert request.url.path == "/v1/search"
            assert dict(request.url.params) == {"name": city, "language": "ru", "count": "1"}
            return httpx.Response(200, json={"results": [{
                "name": "Тестовый город", "country": "Япония", "latitude": 35.5,
                "longitude": 139.7, "timezone": "Asia/Tokyo",
            }]})
        assert dict(request.url.params) == {
            "latitude": "35.5", "longitude": "139.7", "timezone": "Asia/Tokyo",
            "current": "temperature_2m",
        }
        return httpx.Response(200, json={
            "current": {"temperature_2m": 12.5, "time": "2026-12-14T01:15"},
            "current_units": {"temperature_2m": "°C"},
            "timezone": "Asia/Tokyo", "utc_offset_seconds": 32400,
        })

    outcome = run_service("/weather " + city, respond)
    assert calls == ["geocoding-api.open-meteo.com", "api.open-meteo.com"]
    assert outcome.result.source_time.isoformat() == "2026-12-14T01:15:00+09:00"
    assert "Тестовый город, Япония, 14.12.2026 01:15" in outcome.text
    assert outcome.result.usage.external_calls == 2


@pytest.mark.parametrize(("code", "body", "status"), [
    (200, {}, "needs_clarification"), (200, {"results": []}, "needs_clarification"),
    (503, {}, "unavailable"), (200, {"results": [{}]}, "invalid_response"),
])
def test_lookup_without_valid_coordinates_stops(code: int, body: dict, status: str) -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        assert request.url.host == "geocoding-api.open-meteo.com"
        return httpx.Response(code, json=body)

    outcome = run_service("Какая погода в Атлантиде?", respond)
    assert outcome.result.status == status
    assert outcome.result.usage.external_calls == 1
    if status == "needs_clarification":
        assert "Как он пишется?" in outcome.text


def test_forecast_failure_counts_both_calls() -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v1/search":
            return httpx.Response(200, json={"results": [
                {"name": "Лида", "latitude": 53.9, "longitude": 25.3},
            ]})
        assert request.url.params["timezone"] == "auto"
        return httpx.Response(429)

    outcome = run_service("Погода в Лиде", respond)
    assert outcome.result.status == "rate_limited"
    assert outcome.result.usage.external_calls == 2


def test_privacy_blocks_geocoder() -> None:
    assert run_service("Погода в Лиде", pytest.fail, RequestPolicy()).decision.reason_code == "privacy"


@pytest.mark.parametrize(("text", "expected"), [
    ("/help", "@WeatherFriendBot"), ("Что ты умеешь?", "перевести"),
    ("Как позвать бота в чат?", "@WeatherFriendBot"),
    ("Список городов для погоды?", "любой город"),
    ("Какие данные отправляются в облако?", "координаты"),
    ("Когда публикуют курс?", "Нацбанка"),
    ("В каком порядке указывать валюты для курса?", "за один фунт"),
    ("Из какого источника бот получает погоду?", "местное время"),
    ("Ты помнишь предыдущие вопросы?", "текущее обращение"),
    ("В какой теме появится ответ бота?", "там же"),
])
def test_hybrid_help_and_faq(text: str, expected: str) -> None:
    outcome = run_service(text, pytest.fail)
    assert expected in outcome.text
    if text == "/help":
        assert outcome.text.index("@WeatherFriendBot") < outcome.text.index("/help")
