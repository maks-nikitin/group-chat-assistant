import logging

import pytest

from chat_assistant import telegram_adapter
from chat_assistant.main import _safe_polling_log
from chat_assistant.telegram_adapter import RecentUpdates


def test_inflight_and_expiry(monkeypatch: pytest.MonkeyPatch) -> None:
    now = 3
    monkeypatch.setattr(telegram_adapter, "monotonic", lambda: now)
    recent = RecentUpdates(ttl_seconds=2)
    assert recent.claim(15)
    now = 100
    assert not recent.claim(15)
    recent.finish(15)
    now = 101
    assert not recent.claim(15)
    now = 102
    assert recent.claim(15)


def test_library_error_and_trace_are_sanitized() -> None:
    record = logging.LogRecord("aiogram.event", logging.ERROR, "", 0, "body: %s",
                               ("private body",), None)
    record.exc_text = "private exception"
    assert _safe_polling_log(record)
    assert "private" not in record.getMessage() and record.exc_text is None
