import asyncio
import json
import os
from collections.abc import Callable
from dataclasses import replace
from datetime import date
from decimal import Decimal
from itertools import permutations
from typing import Any

import httpx
import pytest

from chat_assistant.catalog import CURRENCIES
from chat_assistant.contracts import ProcessingStatus, Request, RequestPolicy, Route, Usage
from chat_assistant.service import Outcome, build_service
from chat_assistant.settings import FREE_MODEL, OPENROUTER_URL, Settings

EXTERNAL = RequestPolicy(allow_external=True, max_cost=Decimal(0), cost_currency="USD")
TEXT = "Объясни, почему возникает эхо?"
WEATHER = {
    "current": {"time": "2026-01-02T03:15", "temperature_2m": -1.5},
    "current_units": {"temperature_2m": "°C"}, "timezone": "Europe/Minsk",
    "utc_offset_seconds": 10800,
}
COMPLETION = {"model": FREE_MODEL, "choices": [{"message": {"content": "Ответ."}}]}


@pytest.fixture
def config(monkeypatch: pytest.MonkeyPatch) -> Settings:
    for name in os.environ.copy():
        if name.startswith("ASSISTANT_"):
            monkeypatch.delenv(name)
    return Settings(_env_file=None, llm_api_key="fake-test-key",
                    llm_model=FREE_MODEL, llm_base_url=OPENROUTER_URL)


def process(
    config: Settings, message: str, responder: Callable[[httpx.Request], httpx.Response],
    policy: RequestPolicy = EXTERNAL,
) -> tuple[Outcome, list[httpx.Request]]:
    calls = []

    async def run() -> Outcome:
        async def record(request: httpx.Request) -> httpx.Response:
            calls.append(request)
            return responder(request)

        async with httpx.AsyncClient(transport=httpx.MockTransport(record)) as client:
            service = build_service(config, client)
            return await service.process(Request(message, policy=policy))

    return asyncio.run(run()), calls


@pytest.mark.parametrize(("task", "operation"), [
    (TEXT, "explain"), ("Напиши рассказ про Эхо.\nДва предложения!", "generate"),
])
def test_llm_payload_and_zero_spend(config: Settings, task: str, operation: str) -> None:
    stats = {"prompt_tokens": 20, "completion_tokens": 0, "cost": 0}
    outcome, calls = process(config, "/ask " + task, lambda _: httpx.Response(
        200, json=COMPLETION | {"usage": stats}))
    request, = calls
    body = json.loads(request.content)
    assert str(request.url) == OPENROUTER_URL + "/chat/completions"
    assert request.headers["authorization"] == "Bearer fake-test-key"
    assert set(body) == {"model", "max_tokens", "messages", "provider"}
    assert body["model"] == FREE_MODEL and body["max_tokens"] == 512
    assert body["provider"] == {"allow_fallbacks": False,
                                "max_price": {"prompt": 0, "completion": 0, "request": 0}}
    system, user = body["messages"]
    assert user == {"role": "user", "content": task}
    assert system["role"] == "system" and "общие принципы" in system["content"]
    assert outcome.decision.operation == operation and outcome.decision.route == Route.LLM
    assert outcome.result.status == ProcessingStatus.SUCCESS
    assert outcome.text == "Ответ." and outcome.result.source == FREE_MODEL
    assert outcome.result.usage == Usage(1, 20, 0, Decimal(0), "USD", "provider")


@pytest.mark.parametrize(("base", "quote"), permutations(CURRENCIES, 2))
def test_exchange_keeps_direction_and_exact_decimal(config: Settings, base: str, quote: str) -> None:
    body = '{"base":"%s","quote":"%s","rate":1.1234567890123456789,"date":"2020-01-03"}'
    outcome, calls = process(config, f"/rate {base} {quote}", lambda _: httpx.Response(
        200, content=(body % (base, quote)).encode()))
    request, = calls
    assert str(request.url) == (
        f"https://api.frankfurter.dev/v2/providers/ecb/rate/{base.lower()}/{quote.lower()}"
    )
    assert request.method == "GET" and not request.content and "authorization" not in request.headers
    assert outcome.decision.operation == "rate" and outcome.result.status == ProcessingStatus.SUCCESS
    assert outcome.result.source_time == date(2020, 1, 3)
    assert f"1 {base} = 1.1234567890123456789 {quote}" in outcome.text
    assert "ECB" in outcome.text and "03.01.2020" in outcome.text


@pytest.mark.parametrize(("city", "lat", "lon"), [
    ("Гродно", "53.6694", "23.8131"), ("Минск", "53.9006", "27.5590"),
    ("Витебск", "55.1904", "30.2049"), ("Брест", "52.0976", "23.7341"),
])
def test_weather_payload_and_local_timestamp(config: Settings, city: str, lat: str, lon: str) -> None:
    outcome, calls = process(config, f"/weather {city}", lambda _: httpx.Response(200, json=WEATHER))
    request, = calls
    assert request.url.host == "api.open-meteo.com" and request.url.path == "/v1/forecast"
    assert dict(request.url.params) == {
        "latitude": lat, "longitude": lon, "timezone": "Europe/Minsk", "current": "temperature_2m",
    }
    assert not request.content and "authorization" not in request.headers
    assert outcome.result.status == ProcessingStatus.SUCCESS
    assert outcome.result.source_time.isoformat() == "2026-01-02T03:15:00+03:00"
    assert all(part in outcome.text for part in (city, "-1.5 °C", "02.01.2026 03:15", "Open-Meteo"))


@pytest.mark.parametrize("task", [TEXT, "/weather Гродно", "/rate EUR USD"])
@pytest.mark.parametrize(("code", "status"), [
    (400, "invalid_response"), (401, "access_denied"), (403, "access_denied"),
    (429, "rate_limited"), (503, "unavailable"), (307, "unavailable"),
])
def test_http_errors_preserve_choice_and_do_not_retry(config: Settings, task: str, code: int, status: str) -> None:
    outcome, calls = process(config, task, lambda _: httpx.Response(
        code, text="sensitive diagnostic", headers={"Retry-After": "60", "Location": "https://example.org"}))
    assert len(calls) == 1 and outcome.decision.action == "execute"
    assert outcome.result.status == status and "sensitive" not in outcome.text
    assert outcome.result.usage == Usage(external_calls=1)


@pytest.mark.parametrize(("error", "status"), [
    (httpx.ReadTimeout, "timeout"), (httpx.ConnectError, "unavailable"),
])
def test_transport_failure(config: Settings, error: type[httpx.RequestError], status: str) -> None:
    def fail(_: httpx.Request) -> httpx.Response:
        raise error("private")

    outcome, calls = process(config, TEXT, fail)
    assert len(calls) == 1 and outcome.result.status == status
    assert "private" not in outcome.text


@pytest.mark.parametrize(("task", "policy", "reason"), [
    (TEXT, RequestPolicy(), "privacy"),
    ("/weather Гродно", RequestPolicy(), "privacy"),
    ("Объясни эхо только локально", EXTERNAL, "privacy"),
    ("Напиши текст про token=fake", EXTERNAL, "privacy"),
    ("Напиши текст про user_id=1234", EXTERNAL, "privacy"),
    ("/rate EUR", EXTERNAL, "missing_parameter"),
    ("/rate EUR EUR", EXTERNAL, "unsupported_parameter"),
    ("/help", RequestPolicy(), "known_command"),
])
def test_local_outcomes_make_no_calls(config: Settings, task: str, policy: RequestPolicy, reason: str) -> None:
    outcome, calls = process(config, task, pytest.fail, policy)
    assert not calls and outcome.text and outcome.decision.reason_code == reason
    if reason != "known_command":
        assert outcome.result is None


@pytest.mark.parametrize(("override", "task"), [
    ({"llm_api_key": None}, TEXT), ({"llm_enabled": False}, TEXT),
    ({"llm_model": "paid-model"}, TEXT), ({"llm_base_url": "https://example.org"}, TEXT),
    ({"weather_enabled": False}, "/weather Минск"), ({"rate_enabled": False}, "/rate USD EUR"),
])
def test_unavailable_profile_blocks_before_http(config: Settings, override: dict[str, Any], task: str) -> None:
    outcome, calls = process(config.model_copy(update=override), task, pytest.fail)
    assert not calls and outcome.decision.reason_code == "unavailable"


def test_total_deadline_cancels_a_slow_transport(config: Settings) -> None:
    calls = []

    async def slow(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        await asyncio.sleep(5)
        pytest.fail("The request should be cancelled")

    async def run() -> Outcome:
        async with httpx.AsyncClient(transport=httpx.MockTransport(slow)) as client:
            service = build_service(config.model_copy(update={"request_timeout_seconds": 0.05}), client)
            return await service.process(Request(TEXT, policy=replace(EXTERNAL, timeout_seconds=10)))

    outcome = asyncio.run(run())
    assert len(calls) == 1 and outcome.decision.route == Route.LLM
    assert outcome.result.status == "timeout" and outcome.elapsed_seconds < 1


def test_free_route_and_network_settings_are_used(config: Settings) -> None:
    settings = config.model_copy(update={"llm_max_tokens": 96, "network_timeout_seconds": 0.5})
    outcome, calls = process(settings, TEXT, lambda _: httpx.Response(200, json=COMPLETION))
    request, = calls
    assert outcome.result.status == "success"
    assert json.loads(request.content)["max_tokens"] == 96
    assert set(request.extensions["timeout"].values()) == {0.5}


def test_same_service_keeps_concurrent_tasks_and_cookies_separate(config: Settings) -> None:
    tasks = ["Напиши про эхо", "Объясни природу росы", "Составь фразу про снег"]

    async def respond(request: httpx.Request) -> httpx.Response:
        assert "cookie" not in request.headers
        await asyncio.sleep(0)
        messages = json.loads(request.content)["messages"]
        assert len(messages) == 2
        answer = {"model": FREE_MODEL, "choices": [{"message": {"content": messages[1]["content"]}}]}
        return httpx.Response(200, json=answer, headers={"Set-Cookie": "session=test; Path=/"})

    async def run() -> list[str]:
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            service = build_service(config, client)
            results = await asyncio.gather(*(
                service.process(Request(task, policy=EXTERNAL)) for task in tasks[:2]
            ))
            results.append(await service.process(Request(tasks[2], policy=EXTERNAL)))
            return [outcome.text for outcome in results]

    assert asyncio.run(run()) == tasks


def test_faq_fallback_receives_only_current_question(config: Settings) -> None:
    question = "Когда публикуют курс?"
    payloads = []

    def respond(request: httpx.Request) -> httpx.Response:
        payloads.append(json.loads(request.content))
        return httpx.Response(200, json=COMPLETION)

    async def run() -> Outcome:
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            service = build_service(config, client)
            faq = service.router.profiles["faq"]
            service.router.profiles["faq"] = replace(faq, available=False)
            return await service.process(Request(question, policy=EXTERNAL))

    outcome = asyncio.run(run())
    assert outcome.decision.operation == "explain" and outcome.result.status == "success"
    payload, = payloads
    system, user = payload["messages"]
    assert "общие принципы" in system["content"]
    assert user == {"role": "user", "content": question}


@pytest.mark.parametrize(("parameters", "policy", "expected"), [
    ({"city": "Минск", "url": "https://example.org"}, EXTERNAL, "invalid_response"),
    ({"city": "Минск"}, RequestPolicy(), "access_denied"),
])
def test_service_rechecks_decision_before_dispatch(
    config: Settings, parameters: dict, policy: RequestPolicy, expected: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from chat_assistant.contracts import RoutingAction, RoutingDecision

    async def run() -> Outcome:
        async with httpx.AsyncClient(transport=httpx.MockTransport(pytest.fail)) as client:
            service = build_service(config, client)
            decision = RoutingDecision(
                RoutingAction.EXECUTE, "weather", "current_data",
                Route.API, "weather", parameters,
            )
            monkeypatch.setattr(service.router, "decide", lambda _: decision)
            return await service.process(Request("/weather Минск", policy=policy))

    outcome = asyncio.run(run())
    assert outcome.result.status == expected and outcome.result.usage.external_calls == 0


@pytest.mark.parametrize(("http_status", "expected"), [(200, "success"), (429, "rate_limited")])
def test_gemini_sends_only_google_payload(config: Settings, http_status: int, expected: str) -> None:
    from pydantic import SecretStr
    from chat_assistant.clients.gemini import ENDPOINT, MODEL

    settings = config.model_copy(update={"llm_provider": "gemini", "gemini_api_key": SecretStr("google-test")})
    data = COMPLETION | {"model": MODEL, "usage": {"prompt_tokens": 8, "completion_tokens": 6}}
    outcome, calls = process(settings, TEXT, lambda _: httpx.Response(http_status, json=data),
                             RequestPolicy(allow_external=True))
    req, = calls
    assert str(req.url) == ENDPOINT and req.headers["authorization"] == "Bearer google-test"
    body = json.loads(req.content)
    assert set(body) == {"model", "messages", "max_tokens"} and body["model"] == MODEL
    system, user = body["messages"]
    assert system["role"] == "system" and user == {"role": "user", "content": TEXT}
    assert outcome.decision.operation == "explain" and outcome.result.status == expected
    if http_status == 200:
        assert outcome.result.usage == Usage(1, 8, 6)


def test_gemini_respects_key_privacy_and_hard_budget(config: Settings) -> None:
    from pydantic import SecretStr

    settings = config.model_copy(update={"llm_provider": "gemini", "gemini_api_key": None})
    outcome, calls = process(settings, TEXT, pytest.fail, RequestPolicy(allow_external=True))
    assert not calls and outcome.decision.reason_code == "unavailable"
    settings = settings.model_copy(update={"gemini_api_key": SecretStr("google-test")})
    for policy, reason in [(EXTERNAL, "budget"), (RequestPolicy(), "privacy")]:
        outcome, calls = process(settings, TEXT, pytest.fail, policy)
        assert not calls and outcome.decision.reason_code == reason


def test_external_queue_shares_deadline_and_rules_can_run(config: Settings) -> None:
    async def run() -> None:
        entered, release = asyncio.Event(), asyncio.Event()
        calls = 0

        async def slow(_: httpx.Request) -> httpx.Response:
            nonlocal calls
            calls += 1
            entered.set()
            await release.wait()
            return httpx.Response(200, json=WEATHER)

        settings = config.model_copy(update={"max_external_requests": 1})
        async with httpx.AsyncClient(transport=httpx.MockTransport(slow)) as client:
            service = build_service(settings, client)
            weather = Request("/weather Гродно", policy=EXTERNAL)
            first = asyncio.create_task(service.process(weather))
            try:
                await asyncio.wait_for(entered.wait(), 1)
                limited = Request(TEXT, policy=replace(EXTERNAL, timeout_seconds=0.025))
                queued, rules = await asyncio.gather(
                    service.process(limited), service.process(Request("/help")),
                )
                assert queued.decision.route == "LLM" and queued.result.status == "timeout"
                assert queued.result.usage == Usage(external_calls=0)
                assert rules.result.status == "success"
            finally:
                release.set()
                completed = await first
            assert completed.result.status == "success" and calls == 1
            assert (await service.process(weather)).result.status == "success" and calls == 2

    asyncio.run(run())
