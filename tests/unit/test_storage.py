import sqlite3
from contextlib import closing
from decimal import Decimal
from pathlib import Path

from chat_assistant.contracts import (
    ProcessingResult, ProcessingStatus, Route, RoutingAction, RoutingDecision, Usage,
)
from chat_assistant.service import Outcome
from chat_assistant.storage import SQLiteJournal


def test_cost_precision_and_absent_usage(tmp_path: Path) -> None:
    path = tmp_path / "test.sqlite3"
    journal = SQLiteJournal(path)
    decision = RoutingDecision(RoutingAction.EXECUTE, "explain", "explanation",
                               Route.LLM, "explain", {"text": "secret input"})
    for usage in (Usage(1, 9, 4, Decimal("0.0000000000000000123"), "USD", "provider"), None):
        result = ProcessingResult(ProcessingStatus.SUCCESS, "secret reply", usage=usage)
        journal.record(Outcome(decision, result.text, result, 0.125))
    with closing(sqlite3.connect(path)) as reader:
        rows = reader.execute("""
            SELECT elapsed_seconds, external_calls, input_tokens, output_tokens,
                   cost_amount, currency, cost_basis FROM outcomes ORDER BY id
        """).fetchall()
    assert rows == [(0.125, 1, 9, 4, "1.23E-17", "USD", "provider"), (0.125,) + (None,) * 6]
    assert b"secret" not in path.read_bytes()
