from dataclasses import replace
from decimal import Decimal
from itertools import permutations

import pytest

from chat_assistant.catalog import CURRENCIES
from chat_assistant.contracts import Request, RequestPolicy, Route, RoutingAction
from chat_assistant.router import HandlerProfile, Reliability, Router

EXTERNAL = RequestPolicy(allow_external=True)


@pytest.mark.parametrize(("text", "operation", "parameters"), [
    ("/HELP@our_bot", "help", {}),
    ("/WeAtHeR Брест!", "weather", {"city": "Брест"}),
    ("Температура для Минска?", "weather", {"city": "Минск"}),
    ("Узнай погоду в городе Витебске.", "weather", {"city": "Витебск"}),
    ("Погода в «Минске»?", "weather", {"city": "Минск"}),
    ("Один фунт в евро", "rate", {"base": "GBP", "quote": "EUR"}),
    ("/weather Гродно", "weather", {"city": "Гродно"}),
    ("/rate eur/gbp", "rate", {"base": "EUR", "quote": "GBP"}),
    ("Сколько долларов за один фунт?", "rate", {"base": "GBP", "quote": "USD"}),
    ("Сколько в евро стоит доллар?", "rate", {"base": "USD", "quote": "EUR"}),
    ("Сколько евро стоит один фунт?", "rate", {"base": "GBP", "quote": "EUR"}),
    ("Сколько фунтов в одном евро?", "rate", {"base": "EUR", "quote": "GBP"}),
    ("Курс британского фунта в евро?", "rate", {"base": "GBP", "quote": "EUR"}),
])
def test_command_and_normalized_arguments(
    text: str, operation: str, parameters: dict[str, str]
) -> None:
    decision = Router().decide(Request(text, policy=EXTERNAL))
    assert decision.operation == operation
    assert decision.parameters == parameters


@pytest.mark.parametrize("prefix", ["", "/Ask@our_bot "])
def test_llm_receives_original_task(prefix: str) -> None:
    body = "Перепиши «Узнай погоду в Гродно!»\n  Ёлка, EUR/USD — Всё.  "
    request = Request(prefix + body, policy=EXTERNAL)
    decision = Router().decide(request)
    assert decision.operation == "generate"
    assert decision.parameters == {"text": body}
    assert request.text == prefix + body


def test_command_can_be_supplied_separately() -> None:
    router = Router()
    assert router.decide(Request("Минск", "weather", EXTERNAL)).route == Route.API
    conflict = Request("/rate", "weather", EXTERNAL)
    assert router.decide(conflict).reason_code == "unknown_command"


@pytest.mark.parametrize(("text", "reason"), [
    ("Почему летом в городе выше температура?", "explanation"),
    ("Придумай шутку про курс фунта.", "composition"),
    ("Сколько долларов дадут за 250 евро?", "unsupported_parameter"),
    ("Какой курс EUR к USD был вчера?", "unsupported_operation"),
    ("Покажи курс доллара к флорину.", "unsupported_parameter"),
    ("Курс евро или доллара?", "ambiguous_goal"),
    ("Погода в городе?", "missing_parameter"),
    ("Погода, пожалуйста.", "missing_parameter"),
    ("Объясни!", "missing_parameter"),
    ("Какая погода в Бресте? Вычисли площадь квадрата.", "multiple_tasks"),
    ("Что там нового?", "ambiguous_goal"),
    ("Мне нравится погода в Бресте.", "ambiguous_goal"),
    ("Когда ближайший автобус?", "unsupported_operation"),
    ("Какая температура воды в Гродно?", "unsupported_operation"),
    ("Нужен прогноз на неделю в Бресте.", "unsupported_operation"),
    ("/time", "unknown_command"),
    ("/help аргумент", "unsupported_parameter"),
    ("Погода в Лиде?", "unsupported_parameter"),
    ("Погода для Лиды?", "unsupported_parameter"),
    ("Сколько градусов сейчас?", "missing_parameter"),
    ("Курс евро?", "missing_parameter"),
    ("/rate", "missing_parameter"),
    ("/rate XYZ USD", "unsupported_parameter"),
    ("/rate GBP GBP", "unsupported_parameter"),
    ("Курс канадского доллара к евро?", "unsupported_parameter"),
    ("Курс японской иены к фунту?", "unsupported_parameter"),
    ("Какая погода в Минске и Витебске?", "multiple_tasks"),
    ("Погода в Минске и курс евро к фунту?", "multiple_tasks"),
    ("Напиши стих, а затем объясни разницу рифм.", "multiple_tasks"),
    ("Объясни радугу и объясни эхо.", "multiple_tasks"),
    ("/help и /weather Витебск", "multiple_tasks"),
])
def test_semantics_and_arguments(text: str, reason: str) -> None:
    decision = Router().decide(Request(text, policy=EXTERNAL))
    assert decision.reason_code == reason
    if decision.action != RoutingAction.EXECUTE:
        assert decision.route is decision.operation is None
        assert not decision.parameters


@pytest.mark.parametrize("text", [
    "Без внешних сервисов: сочини стих.",
    "Запрещаю передавать данные внешним сервисам. Напиши текст.",
    "/weather Витебск без облака",
    "Без облака, объясни фазу Луны.",
    "Не передавай данные наружу! Составь объявление.",
    "Не используй внешние сервисы. Сколько градусов в Минске?",
    "Какая погода в Гродно? Не отправляй данные в сеть.",
    "Объясни запись password=example-only.",
    "Напиши пример с API_KEY: example-only.",
    "Напиши заметку с Bearer example-only",
    "Поясни строку ASSISTANT_LLM_API_KEY=example-only.",
    "Сколько градусов в Минске? Токен: example-only",
])
def test_privacy_overrides_even_an_unknown_cost(text: str) -> None:
    policy = replace(EXTERNAL, max_cost=Decimal(0), cost_currency="USD")
    decision = Router().decide(Request(text, policy=policy))
    assert (decision.action, decision.reason_code) == (RoutingAction.LIMIT, "privacy")
    assert not decision.parameters


def test_external_closed_by_default_but_rules_still_work() -> None:
    router = Router()
    assert router.decide(Request("Погода в Бресте?")).reason_code == "privacy"
    assert router.decide(Request("/help")).route == Route.RULES


def test_budget_currency_upper_bound_and_deadline() -> None:
    profile = HandlerProfile(True, Reliability.GENERATIVE, Decimal("0.01"), 2)
    router = Router({"explain": profile})
    policy = RequestPolicy(True, 2, Decimal("0.01"), "USD")
    text = "Объясни происхождение гор."
    assert router.decide(Request(text, policy=policy)).operation == "explain"
    for change in [dict(max_cost=Decimal("0.009")), dict(cost_currency="EUR")]:
        limited = replace(policy, **change)
        assert router.decide(Request(text, policy=limited)).reason_code == "budget"
    short_request = Request(text, policy=replace(policy, timeout_seconds=1))
    assert router.decide(short_request).reason_code == "deadline"
    assert Router().decide(Request(text, policy=policy)).reason_code == "budget"


def test_known_outage_is_specific_to_the_service() -> None:
    weather = replace(Router().profiles["weather"], available=False)
    router = Router({"weather": weather})
    decision = router.decide(Request("/weather Брест", policy=EXTERNAL))
    assert decision.reason_code == "unavailable"
    assert router.decide(Request("/rate GBP EUR", policy=EXTERNAL)).route == Route.API


def test_ranking_uses_reliability_then_cost_then_latency_then_route() -> None:
    request = Request(
        "/ask Объясни, в каком порядке указывать валюты для курса?", policy=EXTERNAL
    )
    profile = HandlerProfile(True, Reliability.EXACT_RULE, Decimal(0), 1)
    faster_model = replace(profile, reliability=Reliability.GENERATIVE, expected_seconds=0)
    for faq, explain, expected in [
        (profile, faster_model, Route.RULES),
        (replace(profile, cost_bound_usd=Decimal("0.01")), profile, Route.LLM),
        (replace(profile, expected_seconds=2), profile, Route.LLM),
        (profile, profile, Route.RULES),
        (replace(profile, available=False), profile, Route.LLM),
    ]:
        decision = Router({"faq": faq, "explain": explain}).decide(request)
        assert decision.route == expected
        if expected == Route.LLM:
            assert decision.operation == "explain"
            assert decision.parameters == {"text": request.text.removeprefix("/ask ")}
    local = replace(request, policy=RequestPolicy())
    limited = Router({"faq": replace(profile, available=False)}).decide(local)
    assert limited.reason_code == "privacy"


@pytest.mark.parametrize(("cost", "seconds"), [
    (Decimal("-1"), None), (Decimal("NaN"), None), (None, float("inf")), (None, -1),
])
def test_invalid_profile(cost: Decimal | None, seconds: float | None) -> None:
    with pytest.raises(ValueError):
        HandlerProfile(True, Reliability.DOMAIN_SOURCE, cost, seconds)


@pytest.mark.parametrize(("base", "quote"), permutations(CURRENCIES, 2))
def test_each_pair_with_direct_and_reverse_word_order(base: str, quote: str) -> None:
    router = Router()
    for text in [f"/rate {base} {quote}", f"Сколько {quote} за один {base}?"]:
        decision = router.decide(Request(text, policy=EXTERNAL))
        assert decision.operation == "rate"
        assert decision.parameters == {"base": base, "quote": quote}


def test_model_cannot_supply_facts_about_bot_configuration() -> None:
    router = Router({"faq": replace(Router().profiles["faq"], available=False)})
    decision = router.decide(Request("Что умеет этот бот?", policy=EXTERNAL))
    assert decision.reason_code == "unavailable"
