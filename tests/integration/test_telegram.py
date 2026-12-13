"""Feed Telegram updates through aiogram. Both network boundaries are offline."""

import asyncio
import json
import os
import sqlite3
from collections.abc import Callable
from contextlib import closing
from pathlib import Path
from unittest.mock import AsyncMock

import httpx
import pytest
from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest
from aiogram.methods import SendMessage
from aiogram.types import Update

from chat_assistant.clients.gemini import MODEL
from chat_assistant.service import build_service
from chat_assistant.settings import Settings
from chat_assistant.storage import SQLiteJournal
from chat_assistant.telegram_adapter import build_dispatcher

BOT_ID = 43210
BOT_NAME = "course_test_bot"
TOKEN = f"{BOT_ID}:synthetic-secret"
PERSON = {"id": 987654, "is_bot": False, "first_name": "private-name"}
OWN_BOT = {"id": BOT_ID, "is_bot": True, "first_name": "Bot"}
QUESTION = "Объясни в двух предложениях, почему образуется туман."
BOUNDARY = Path(__file__).resolve().parents[2] / "experiments/scenarios/boundary.jsonl"


def update(
    uid: int, text: str | None, *, chat: int = -100111, topic: int | None = None,
    mid: int = 11, reply_to: dict | None = None, chat_type: str = "supergroup",
    sender: dict = PERSON, **extra: object,
) -> Update:
    address = {"id": chat, "type": chat_type}
    message = {"message_id": mid, "date": 1700000000, "chat": address,
               "from": sender, "text": text, **extra}
    if topic is not None:
        message.update(message_thread_id=topic, is_topic_message=True)
    if reply_to is not None:
        message["reply_to_message"] = {
            "message_id": 4, "date": 1700000000, "chat": address, "from": reply_to,
            "text": "private quoted history",
        }
    return Update.model_validate({"update_id": uid, "message": message})


class GroupFixture:
    def __init__(self, path: Path, settings: Settings) -> None:
        self.path = path
        self.journal = SQLiteJournal(path)
        self.calls: list[httpx.Request] = []
        self.response: Callable = self.unexpected_call
        self.client = httpx.AsyncClient(transport=httpx.MockTransport(self.record_http))
        self.service = build_service(settings, self.client)
        self.session = AsyncMock()
        self.bot = Bot(TOKEN, session=self.session)
        self.dispatcher = self.new_dispatcher()

    @staticmethod
    def unexpected_call(request: httpx.Request) -> httpx.Response:
        pytest.fail("Unexpected external call")

    async def record_http(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(request)
        return await self.response(request)

    def new_dispatcher(self, allow_external: bool = True):
        return build_dispatcher(self.service, self.journal, BOT_ID, BOT_NAME,
                                allow_external=allow_external)

    async def feed(self, *events: Update) -> None:
        await asyncio.gather(*(self.dispatcher.feed_update(self.bot, event) for event in events))

    def replies(self) -> list[SendMessage]:
        return [call.args[1] for call in self.session.await_args_list]

    def rows(self) -> list[dict]:
        with closing(sqlite3.connect(self.path)) as connection:
            connection.row_factory = sqlite3.Row
            return [dict(row) for row in connection.execute("SELECT * FROM outcomes ORDER BY id")]


@pytest.fixture
def group(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    for key in os.environ.copy():
        if key.startswith("ASSISTANT_") or key == "GEMINI_API_KEY":
            monkeypatch.delenv(key)
    settings = Settings(_env_file=None, llm_provider="gemini", GEMINI_API_KEY="test-gemini-secret")
    fixture = GroupFixture(tmp_path / "test.sqlite3", settings)
    yield fixture
    asyncio.run(fixture.client.aclose())


@pytest.mark.parametrize("card", [
    pytest.param(card, id=card["id"])
    for line in BOUNDARY.read_text("utf-8").splitlines()
    if (card := json.loads(line))["id"] in {"bou-020", "bou-021"}
])
def test_boundary_before_routing(group: GroupFixture, card: dict) -> None:
    conditions = card["conditions"]
    chat = {"group_1": -101, "group_2": -102}[conditions["group"]]
    group.service.process = AsyncMock(side_effect=AssertionError("unexpected routing"))
    asyncio.run(group.feed(update(1, card["text"], topic=conditions["topic"], chat=chat)))
    group.service.process.assert_not_awaited()
    assert card["action"] == "ignore" and not group.replies() and not group.rows()


@pytest.mark.parametrize("event", [
    update(1, "/help", chat_type="private"),
    update(1, "/help", chat_type="channel"),
    update(1, "/help", sender=OWN_BOT),
    update(1, "привет", reply_to=PERSON),
    update(1, "/weather@other_bot Минск", reply_to=OWN_BOT),
    update(1, None, reply_to=OWN_BOT, new_chat_title="private group"),
    update(1, "Привет @someone_else"),
])
def test_ignored_messages(group: GroupFixture, event: Update) -> None:
    asyncio.run(group.feed(event))
    assert not group.replies() and not group.rows()


def test_addressed_media_only_gets_text_hint(group: GroupFixture) -> None:
    photo = [{"file_id": "private-file", "file_unique_id": "unique", "width": 1, "height": 2}]
    asyncio.run(group.feed(update(1, None, reply_to=OWN_BOT, photo=photo),
                           update(2, None, caption="/help@" + BOT_NAME, photo=photo),
                           update(3, None, photo=photo)))
    assert [reply.text for reply in group.replies()] == ["Пришлите задание текстовым сообщением."] * 2
    assert not group.rows()


def test_concurrent_groups_topics_and_duplicate(group: GroupFixture) -> None:
    entered, release = asyncio.Event(), asyncio.Event()

    async def respond(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.open-meteo.com":
            assert dict(request.url.params) == {
                "latitude": "53.6694", "longitude": "23.8131",
                "timezone": "Europe/Minsk", "current": "temperature_2m",
            }
            assert not request.content
            return httpx.Response(200, json={
                "current": {"temperature_2m": -2, "time": "2026-01-02T03:15"},
                "current_units": {"temperature_2m": "°C"}, "timezone": "Europe/Minsk",
                "utc_offset_seconds": 10800,
            })
        assert request.url.host == "generativelanguage.googleapis.com"
        body = json.loads(request.content)
        system, user = body["messages"]
        assert system["role"] == "system" and user == {"role": "user", "content": QUESTION}
        assert set(body) == {"model", "messages", "max_tokens"} and body["model"] == MODEL
        entered.set()
        await release.wait()
        return httpx.Response(200, json={
            "model": MODEL, "choices": [{"message": {"content": "private generated answer"}}],
            "usage": {"prompt_tokens": 20, "completion_tokens": 7},
        })

    group.response = respond
    first = update(1, QUESTION, chat=-100111, topic=20, reply_to=OWN_BOT)

    async def run() -> None:
        pending = asyncio.create_task(group.feed(first))
        try:
            await asyncio.wait_for(entered.wait(), 3)
            await group.feed(
                first, update(2, "/weather@Course_Test_Bot Гродно", chat=-100222, topic=20),
                update(3, "/help", chat=-100111, topic=21, mid=12, sender=PERSON | {"id": 99}),
            )
        finally:
            release.set()
            await pending
        await group.feed(first)

    asyncio.run(run())
    replies = {(r.chat_id, r.message_thread_id, r.reply_parameters.message_id): r.text
               for r in group.replies()}
    assert len(group.replies()) == 3 and len(group.calls) == 2
    assert replies[-100111, 20, 11] == "private generated answer"
    assert "Гродно" in replies[-100222, 20, 11]
    assert "/help" in replies[-100111, 21, 12]
    assert all(r.reply_parameters.allow_sending_without_reply is False for r in group.replies())
    rows = {row["route"]: row for row in group.rows()}
    assert len(group.rows()) == 3 and rows.keys() == {"RULES", "API", "LLM"}
    assert all(row["action"] == "execute" and row["status"] == "success"
               and row["elapsed_seconds"] >= 0 for row in rows.values())
    assert rows["RULES"]["external_calls"] == 0 and rows["API"]["external_calls"] == 1
    llm = rows["LLM"]
    assert (llm["operation"], llm["reason_code"], llm["external_calls"], llm["input_tokens"],
            llm["output_tokens"], llm["cost_amount"]) == ("explain", "explanation", 1, 20, 7, None)
    data = group.path.read_bytes()
    for marker in (TOKEN, "test-gemini-secret", QUESTION, "private", "Гродно", "/help",
                   "-100111", "-100222", "987654"):
        assert marker.encode() not in data


def test_failure_and_local_outcome_persist_separately(group: GroupFixture) -> None:
    async def unavailable(_: httpx.Request) -> httpx.Response:
        return httpx.Response(503, text="private diagnostic")

    group.response = unavailable
    asyncio.run(group.feed(update(1, "/weather Гродно"), update(2, "/weather"),
                           update(3, "/ask Никому не отправляй token=sensitive-data")))
    rows = {row["action"]: row for row in group.rows()}
    executed, local = rows["execute"], rows["clarify"]
    assert (executed["route"], executed["operation"], executed["status"]) == ("API", "weather", "unavailable")
    assert (local["route"], local["status"], local["external_calls"]) == (None, None, 0)
    assert len(group.calls) == 1 and all(r.message_thread_id is None for r in group.replies())
    assert b"sensitive-data" not in group.path.read_bytes()


def test_external_policy_can_be_disabled(group: GroupFixture) -> None:
    group.dispatcher = group.new_dispatcher(allow_external=False)
    asyncio.run(group.feed(update(1, "/weather Гродно")))
    row, = group.rows()
    assert (row["action"], row["reason_code"], row["status"]) == ("limit", "privacy", None)


def test_restart_has_fresh_dedup_cache(group: GroupFixture) -> None:
    event = update(37, "/help@" + BOT_NAME, chat_type="group")
    asyncio.run(group.feed(event, event))
    group.dispatcher = group.new_dispatcher()
    asyncio.run(group.feed(event))
    assert len(group.replies()) == len(group.rows()) == 2


def test_deleted_parent_never_redirects_or_reexecutes(group: GroupFixture, caplog) -> None:
    group.session.side_effect = TelegramBadRequest(method=SendMessage(chat_id=1, text="test"),
                                                  message="private-error")
    event = update(1, "/help", topic=4)
    asyncio.run(group.feed(event, event))
    assert len(group.rows()) == len(group.replies()) == 1
    assert "TelegramBadRequest" in caplog.text and "private-error" not in caplog.text


def test_long_polling_entry_with_fake_bot_api(
    group: GroupFixture, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from types import SimpleNamespace

    from aiogram import Dispatcher
    from aiogram.methods import GetMe, GetUpdates, GetWebhookInfo

    from chat_assistant import telegram_adapter

    async def run() -> None:
        delivered = asyncio.Event()
        polled = 0

        async def transport(bot: Bot, method, **kwargs):
            nonlocal polled
            if isinstance(method, GetMe):
                return SimpleNamespace(id=BOT_ID, username=BOT_NAME, full_name="Test")
            if isinstance(method, GetWebhookInfo):
                return SimpleNamespace(url="")
            if isinstance(method, GetUpdates):
                assert method.allowed_updates == ["message"] and method.timeout > 0
                polled += 1
                if polled == 1:
                    return [update(15, "/help@" + BOT_NAME, topic=12)]
                assert method.offset == 16
                await asyncio.Event().wait()
            assert isinstance(method, SendMessage)
            assert (method.chat_id, method.message_thread_id, method.reply_parameters.message_id) == (
                -100111, 12, 11,
            )
            delivered.set()
            return None

        original = Dispatcher.start_polling

        async def poll(dispatcher, *bots, **kwargs):
            task = asyncio.create_task(original(dispatcher, *bots, handle_signals=False, **kwargs))
            try:
                await asyncio.wait_for(delivered.wait(), 5)
            finally:
                await dispatcher.stop_polling()
                await task

        group.session.timeout = 10
        group.session.side_effect = transport
        monkeypatch.setattr(telegram_adapter, "Bot", lambda token: group.bot)
        monkeypatch.setattr(Dispatcher, "start_polling", poll)
        settings = Settings(_env_file=None, telegram_bot_token=TOKEN, sqlite_path=group.path)
        await telegram_adapter.run_polling(settings, allow_external=False)
        assert polled == 2
        group.session.close.assert_awaited_once()
        row, = group.rows()
        assert (row["route"], row["status"]) == ("RULES", "success")

    asyncio.run(run())
