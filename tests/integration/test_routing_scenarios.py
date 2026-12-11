"""Stage four compares decisions only. The held-out split is never loaded."""

import json
from dataclasses import replace
from decimal import Decimal
from pathlib import Path

import pytest

from chat_assistant.catalog import SCENARIO_PROFILE, route_for
from chat_assistant.contracts import (
    Request, RequestPolicy, Route, RoutingAction, RoutingDecision,
)
from chat_assistant.router import Router

DIRECTORY = Path(__file__).resolve().parents[2] / "experiments/scenarios"


def cases(split: str) -> list:
    lines = (DIRECTORY / split).read_text("utf-8").splitlines()
    rows = [json.loads(line) for line in lines]
    return [
        pytest.param(row, id=row["id"]) for row in rows
        if row["conditions"]["address"] in {"own_command", "reply_to_bot"}
    ]


@pytest.mark.parametrize("row", cases("development.jsonl") + cases("boundary.jsonl"))
def test_addressed_decision(row: dict) -> None:
    conditions = SCENARIO_PROFILE | row["conditions"]
    policy = RequestPolicy(
        allow_external=conditions["allow_external"],
        timeout_seconds=conditions["timeout_seconds"],
        max_cost=Decimal(conditions["max_cost_usd"]),
        cost_currency="USD",
    )
    profiles = Router().profiles.copy()
    for operation, profile in profiles.items():
        route = route_for(operation)
        if route == Route.LLM:
            bound = conditions["llm_cost_bound_usd"]
            profile = replace(
                profile, cost_bound_usd=None if bound is None else Decimal(bound),
                expected_seconds=conditions.get("llm_expected_seconds"),
            )
        profiles[operation] = replace(
            profile, available=conditions.get("unavailable") not in {operation, route}
        )
    request = Request(row["text"], policy=policy)
    # Injected execution errors are downstream of this assertion.
    decision = Router(profiles).decide(request)
    assert decision == RoutingDecision(
        RoutingAction(row["action"]), row["intent"], row["reason"],
        Route(row["route"]) if row["route"] else None,
        row["operation"], row["parameters"],
    )
