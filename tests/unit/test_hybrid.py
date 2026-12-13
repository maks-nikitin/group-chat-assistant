from datetime import datetime

import pytest
from aiogram.types import Chat, Message, User

from chat_assistant.contracts import Request, RequestPolicy
from chat_assistant.hybrid import HybridRouter
from chat_assistant.telegram_adapter import addressed_request

EXTERNAL = RequestPolicy(allow_external=True)


@pytest.mark.parametrize(("text", "operation"), [
    ("что там на улице в Минске, холодно?", "weather"),
    ("кто написал Войну и мир?", "answer"),
    ("переведи на английский: доброе утро", "translate"),
    ("курс доллара к рублю", "byn_rate"),
    ("напиши поздравление для @ivan_petrov", "generate"),
    ("привет", "greet"),
])
def test_hybrid_routes(text, operation):
    assert HybridRouter().decide(Request(text, policy=EXTERNAL)).operation == operation


@pytest.mark.parametrize(("text", "reason"), [
    ("какая погода в Гродно завтра?", "unsupported_operation"),
    ("мой password=qwerty123, почему не подходит?", "privacy"),
])
def test_hybrid_refuses(text, reason):
    assert HybridRouter().decide(Request(text, policy=EXTERNAL)).reason_code == reason


def test_local_only_blocks_the_model():
    assert HybridRouter().decide(Request("кто такой Тьюринг?")).reason_code == "privacy"


def test_plain_mention_addresses_the_bot():
    message = Message(
        message_id=1, date=datetime.now(), chat=Chat(id=-1, type="group"),
        from_user=User(id=2, is_bot=False, first_name="a"),
        text="@Our_Bot кто такой Тьюринг?",
    )
    request = addressed_request(message, 1, "our_bot", EXTERNAL)
    assert request is not None and request.text == "кто такой Тьюринг?"
