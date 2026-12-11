import asyncio

import pytest

from chat_assistant.catalog import COMMANDS, FAQ_TOPICS, REASONS, valid_parameters
from chat_assistant.contracts import (
    ProcessingStatus, Request, RoutingAction, RoutingDecision, Usage,
)
from chat_assistant.handlers import Handler
from chat_assistant.handlers.rules import RulesHandler, local_reply
from chat_assistant.router import Router

TOPICS = {
    "capabilities": ("Что ты умеешь?", "справку"),
    "addressing": ("Как позвать бота в чат?", "/ask@"),
    "privacy": ("Какие данные отправляются в облако?", "идентификаторы"),
    "weather_cities": ("Список городов для погоды?", "Витебск"),
    "rate_date": ("Когда публикуют курс?", "рабочий день"),
    "rate_direction": ("В каком порядке указывать валюты для курса?", "/rate GBP EUR"),
    "weather_source": ("Из какого источника бот получает погоду?", "Open-Meteo"),
    "context": ("Ты помнишь предыдущие вопросы?", "Повторите цель"),
    "reply_destination": ("В какой теме появится ответ бота?", "той же теме"),
}


def test_all_faq_topics_follow_real_handler_contract() -> None:
    handler: Handler = RulesHandler()
    assert TOPICS.keys() == set(FAQ_TOPICS)
    for topic, (text, expected) in TOPICS.items():
        decision = Router().decide(Request(text))
        assert decision.operation == "faq" and decision.parameters == {"topic": topic}
        result = asyncio.run(
            handler.handle("faq", decision.parameters, remaining_seconds=1)
        )
        assert result.status == ProcessingStatus.SUCCESS
        assert expected in result.text
        assert result.usage == Usage(external_calls=0)


def test_help_contains_all_commands_and_local_policy() -> None:
    result = asyncio.run(RulesHandler().handle("help", {}, remaining_seconds=1))
    assert all(f"/{command}" in result.text for command in COMMANDS)
    assert "прямой ответ" in result.text and "История переписки" in result.text


@pytest.mark.parametrize(("operation", "params", "seconds", "status"), [
    ("help", {}, 0, ProcessingStatus.TIMEOUT),
    ("weather", {"city": "Минск"}, 1, ProcessingStatus.INVALID_RESPONSE),
    ("faq", {"topic": "unknown"}, 1, ProcessingStatus.INVALID_RESPONSE),
    ("help", {"text": "лишнее"}, 1, ProcessingStatus.INVALID_RESPONSE),
])
def test_rules_failure(
    operation: str, params: dict, seconds: float, status: ProcessingStatus
) -> None:
    result = asyncio.run(
        RulesHandler().handle(operation, params, remaining_seconds=seconds)
    )
    assert result.status == status and result.usage.external_calls == 0


@pytest.mark.parametrize(
    "action", [RoutingAction.CLARIFY, RoutingAction.LIMIT, RoutingAction.REJECT]
)
def test_local_response_for_every_reason(action: RoutingAction) -> None:
    for reason in REASONS[action]:
        assert local_reply(RoutingDecision(action, "rate", reason)).strip()


def test_only_catalog_arguments_are_valid() -> None:
    assert valid_parameters("explain", {"text": "Почему?"})
    assert not valid_parameters("rate", {"base": "EUR", "quote": "EUR"})
    assert not valid_parameters("faq", {"topic": "weather_cities", "text": "лишнее"})
    assert not valid_parameters("weather", {"city": "Париж"})
