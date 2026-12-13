"""Technical measurements for addressed requests. No delivery or message data."""

import sqlite3
from contextlib import closing
from pathlib import Path

from chat_assistant.contracts import Usage
from chat_assistant.router import POLICY_VERSION
from chat_assistant.service import Outcome


class SQLiteJournal:
    def __init__(self, path: Path) -> None:
        self.path = path
        with closing(sqlite3.connect(path)) as connection:
            connection.execute("""
                CREATE TABLE IF NOT EXISTS outcomes (
                    id INTEGER PRIMARY KEY,
                    recorded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    policy_version INTEGER NOT NULL,
                    action TEXT NOT NULL, request_type TEXT NOT NULL,
                    route TEXT, operation TEXT, reason_code TEXT NOT NULL,
                    status TEXT, elapsed_seconds REAL NOT NULL,
                    external_calls INTEGER, input_tokens INTEGER, output_tokens INTEGER,
                    cost_amount TEXT, currency TEXT, cost_basis TEXT
                )
            """)
            connection.commit()

    def record(self, outcome: Outcome) -> None:
        decision = outcome.decision
        result = outcome.result
        usage = (result.usage or Usage()) if result else Usage(external_calls=0)
        values = (
            POLICY_VERSION, decision.action, decision.request_type, decision.route, decision.operation,
            decision.reason_code, result.status if result else None, outcome.elapsed_seconds,
            usage.external_calls, usage.input_tokens, usage.output_tokens,
            str(usage.cost_amount) if usage.cost_amount is not None else None,
            usage.currency, usage.cost_basis,
        )
        with closing(sqlite3.connect(self.path)) as connection:
            connection.execute("""
                INSERT INTO outcomes (
                    policy_version, action, request_type, route, operation, reason_code, status,
                    elapsed_seconds, external_calls, input_tokens, output_tokens,
                    cost_amount, currency, cost_basis
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, values)
            connection.commit()
