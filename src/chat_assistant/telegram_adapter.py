"""Group message addressing and delivery at the Telegram boundary."""

import asyncio
import logging
import re
import sqlite3
from collections import OrderedDict
from time import monotonic

import httpx
from aiogram import Bot, Dispatcher
from aiogram.exceptions import TelegramAPIError
from aiogram.types import LinkPreviewOptions, Message, ReplyParameters, Update

from chat_assistant.contracts import Request, RequestPolicy
from chat_assistant.service import AssistantService, build_service
from chat_assistant.settings import Settings
from chat_assistant.storage import SQLiteJournal

logger = logging.getLogger(__name__)
_COMMAND = re.compile(r"^/([a-zA-Z0-9_]+)(?:@([a-zA-Z0-9_]+))?(?=\s|$)")
_MEDIA = {
    "animation", "audio", "checklist", "contact", "dice", "document", "game",
    "live_photo", "location", "paid_media", "photo", "poll", "sticker", "story",
    "venue", "video", "video_note", "voice",
}


class RecentUpdates:
    """Claim before the first await. Keep completed IDs for one hour."""

    def __init__(self, ttl_seconds: float = 3600) -> None:
        self.ttl_seconds = ttl_seconds
        self.active: set[int] = set()
        self.completed: OrderedDict[int, float] = OrderedDict()

    def claim(self, update_id: int) -> bool:
        now = monotonic()
        while self.completed and next(iter(self.completed.values())) <= now:
            self.completed.popitem(last=False)
        if update_id in self.active or update_id in self.completed:
            return False
        self.active.add(update_id)
        return True

    def finish(self, update_id: int) -> None:
        self.active.remove(update_id)
        self.completed[update_id] = monotonic() + self.ttl_seconds


def addressed_request(
    message: Message, bot_id: int, username: str, policy: RequestPolicy,
) -> Request | None:
    if (
        message.chat.type not in {"group", "supergroup"} or message.sender_chat
        or not message.from_user or message.from_user.is_bot
    ):
        return None
    if message.content_type != "text" and message.content_type not in _MEDIA:
        return None
    text = message.text or message.caption or ""
    command_text = text.lstrip()
    command = _COMMAND.match(command_text)
    parent = message.reply_to_message
    reply = bool(parent and parent.from_user and parent.from_user.id == bot_id)
    if command:
        target = command[2]
        if target and target.casefold() != username.casefold():
            return None
        text = "/" + command[1] + command_text[command.end():]
    elif command_text.startswith("/"):
        return None
    else:
        mention = re.compile(rf"(?<!\w)@{re.escape(username)}(?!\w)", re.IGNORECASE)
        if mention.search(text):
            text = mention.sub("", text).strip(" ,:")
        elif not reply:
            return None
    return Request(text, command=command[1] if command else None, policy=policy)


def build_dispatcher(
    service: AssistantService, journal: SQLiteJournal, bot_id: int, username: str,
    *, allow_external: bool,
) -> Dispatcher:
    dispatcher = Dispatcher(disable_fsm=True)
    recent = RecentUpdates()
    policy = RequestPolicy(allow_external=allow_external)

    @dispatcher.message()
    async def on_message(message: Message, event_update: Update, bot: Bot) -> None:
        request = addressed_request(message, bot_id, username, policy)
        if request is None or not recent.claim(event_update.update_id):
            return
        try:
            if message.text is None:
                answer = "Пришлите задание текстовым сообщением."
            else:
                outcome = await service.process(request)
                answer = outcome.text
                try:
                    await asyncio.to_thread(journal.record, outcome)
                except sqlite3.Error:
                    logger.error("SQLite could not record the processing outcome.")
            # All parts keep the same destination, even when another request finishes first.
            for start in range(0, len(answer), 4096):
                await bot.send_message(
                    chat_id=message.chat.id,
                    message_thread_id=message.message_thread_id if message.is_topic_message else None,
                    reply_parameters=ReplyParameters(
                        message_id=message.message_id, allow_sending_without_reply=False,
                    ),
                    text=answer[start:start + 4096],
                    link_preview_options=LinkPreviewOptions(is_disabled=True),
                )
        except TelegramAPIError as error:
            logger.warning("Telegram reply failed (%s).", type(error).__name__)
        finally:
            recent.finish(event_update.update_id)

    return dispatcher


async def run_polling(
    settings: Settings, *, allow_external: bool, hybrid: bool = True,
) -> None:
    if settings.telegram_bot_token is None:
        raise ValueError("Missing bot token.")
    async with (
        Bot(settings.telegram_bot_token.get_secret_value()) as bot,
        httpx.AsyncClient() as client,
    ):
        identity = await bot.me()
        if not identity.username:
            raise ValueError("Missing bot username.")
        if (await bot.get_webhook_info()).url:
            raise ValueError("An outgoing webhook is active.")
        dispatcher = build_dispatcher(
            build_service(settings, client, hybrid=hybrid, bot_username=identity.username), SQLiteJournal(settings.sqlite_path),
            identity.id, identity.username, allow_external=allow_external,
        )
        logger.info("Starting Telegram long polling.")
        await dispatcher.start_polling(bot, allowed_updates=["message"], close_bot_session=False)
