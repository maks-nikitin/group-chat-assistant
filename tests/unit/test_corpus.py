"""Offline checks of the hand-labelled scenarios, independent of any router."""

import hashlib
import json
import re
from collections import Counter
from decimal import Decimal
from itertools import combinations
from pathlib import Path

import pytest

from chat_assistant.contracts import (
    ProcessingStatus,
    Request,
    RequestPolicy,
    Route,
    RoutingAction,
    RoutingDecision,
)

DIRECTORY = Path(__file__).resolve().parents[2] / "experiments" / "scenarios"
CATALOG = json.loads((DIRECTORY / "catalog.json").read_text(encoding="utf-8"))


def read_split(name: str) -> list[dict]:
    content = (DIRECTORY / f"{name}.jsonl").read_text(encoding="utf-8")
    return [json.loads(line) for line in content.splitlines()]


SPLITS = {
    name: read_split(name)
    for name in ("development", "control", "boundary")
}
FIELDS = {
    "id", "family", "text", "intent", "action", "route", "operation",
    "parameters", "conditions", "reason", "status", "criteria",
}
BOUNDARY_TYPES = {
    "ambiguous", "missing_parameter", "unknown_command", "unsupported",
    "multiple_tasks", "privacy", "budget", "unavailable", "unaddressed",
    "intent_conflict", "execution_failure", "deadline",
}
UNDIRECTED = {"group_message", "other_command"}
EXTRA_CONDITIONS = {
    "llm_cost_bound_usd", "unavailable", "injected_status",
    "timeout_seconds", "llm_expected_seconds",
}


def normalized_text(text: str) -> str:
    text = text.casefold().replace("ё", "е").removeprefix("/ask ")
    return " ".join(re.findall(r"\w+", text))


def test_corpus_has_unique_ids_texts_and_separate_families() -> None:
    rows = [row for split in SPLITS.values() for row in split]
    assert len({row["id"] for row in rows}) == len(rows)
    assert len({normalized_text(row["text"]) for row in rows}) == len(rows)
    for left, right in combinations(SPLITS.values(), 2):
        left_families = {row["family"] for row in left}
        assert left_families.isdisjoint(row["family"] for row in right)


@pytest.mark.parametrize("split", ["development", "control"])
def test_unambiguous_distribution(split: str) -> None:
    rows = SPLITS[split]
    routes = Counter(row["route"] for row in rows)
    assert routes == {"API": 20, "LLM": 20, "RULES": 20}
    api_rows = [row for row in rows if row["route"] == "API"]
    operations = Counter(row["operation"] for row in api_rows)
    assert operations == {"weather": 10, "rate": 10}
    assert {row["action"] for row in rows} == {"execute"}
    assert {row["status"] for row in rows} == {"success"}


def test_boundary_coverage() -> None:
    rows = SPLITS["boundary"]
    assert len(rows) >= 20
    assert {row["boundary_type"] for row in rows} == BOUNDARY_TYPES
    assert {row["action"] for row in rows} == set(RoutingAction) | {"ignore"}


def test_catalog_coverage() -> None:
    rows = [row for split in SPLITS.values() for row in split]
    assert set(CATALOG["reasons"]) == set(RoutingAction) | {"ignore"}
    operations = {row["operation"] for row in rows if row["operation"]}
    topics = {
        row["parameters"]["topic"] for row in rows if row["operation"] == "faq"
    }
    assert operations == set(CATALOG["operations"])
    assert topics == set(CATALOG["faq_topics"])
    assert CATALOG["commands"] == {
        "ask": None, "help": "help", "rate": "rate", "weather": "weather",
    }


@pytest.mark.parametrize(("filename", "digest"), [
    ("control.jsonl",
     "36ddce03458e58cd13499873e190ef423f94cc8ee72aa40bd387aa22ce5d0e47"),
    ("catalog.json",
     "2a5404fc26e05c4cfca8db743b6a4fd953ecb7692f661cbc10805ee824c603d1"),
])
def test_frozen_reference_files(filename: str, digest: str) -> None:
    # Universal newlines make the freeze reproducible in Windows checkouts.
    content = (DIRECTORY / filename).read_text(encoding="utf-8")
    assert hashlib.sha256(content.encode("utf-8")).hexdigest() == digest


def check_conditions(conditions: dict) -> RequestPolicy:
    required = {"address", "group", "topic", "allow_external"}
    assert required <= conditions.keys() <= required | EXTRA_CONDITIONS
    addresses = UNDIRECTED | {"own_command", "reply_to_bot"}
    assert conditions["address"] in addresses
    assert re.fullmatch(r"group_[1-9]\d*", conditions["group"])
    topic = conditions["topic"]
    assert topic is None or (type(topic) is int and topic > 0)
    assert type(conditions["allow_external"]) is bool

    profile = CATALOG["profile"] | conditions
    seconds = profile["timeout_seconds"]
    assert type(seconds) in (int, float) and seconds > 0
    if "llm_expected_seconds" in conditions:
        latency = conditions["llm_expected_seconds"]
        assert type(latency) in (int, float) and latency > 0
    for field in ("max_cost_usd", "llm_cost_bound_usd"):
        amount = profile[field]
        if amount is None and field == "llm_cost_bound_usd":
            continue
        assert isinstance(amount, str) and Decimal(amount).is_finite()
        assert Decimal(amount) >= 0
    if "unavailable" in conditions:
        assert conditions["unavailable"] in {"LLM", "rate", "weather"}
    if "injected_status" in conditions:
        status = ProcessingStatus(conditions["injected_status"])
        assert status != ProcessingStatus.SUCCESS
    return RequestPolicy(
        allow_external=conditions["allow_external"], timeout_seconds=seconds,
        max_cost=Decimal(profile["max_cost_usd"]), cost_currency="USD",
    )


def check_execution(
    row: dict, decision: RoutingDecision, request: Request
) -> None:
    spec = CATALOG["operations"][decision.operation]
    assert decision.route == Route(spec["route"])
    assert decision.request_type == decision.operation
    assert decision.parameters.keys() == spec["parameters"].keys()
    for key, domain in spec["parameters"].items():
        value = decision.parameters[key]
        if domain == "request_text":
            assert value == request.text.removeprefix("/ask ")
        else:
            assert isinstance(value, str) and value in CATALOG[domain]
    if decision.operation == "rate":
        assert decision.parameters["base"] != decision.parameters["quote"]
    if decision.route != Route.RULES:
        assert request.policy.allow_external
        assert row["conditions"].get("unavailable") not in {
            decision.operation, decision.route.value,
        }
    if request.command and request.command != "ask":
        assert CATALOG["commands"][request.command] == decision.operation
    expected_status = row["conditions"].get("injected_status", "success")
    assert ProcessingStatus(row["status"]) == expected_status


@pytest.mark.parametrize(("split", "row"), [
    pytest.param(split, row, id=row["id"])
    for split, rows in SPLITS.items() for row in rows
])
def test_scenario_matches_contracts(split: str, row: dict) -> None:
    fields = FIELDS | ({"boundary_type"} if split == "boundary" else set())
    assert row.keys() == fields
    assert re.fullmatch(rf"{split[:3]}-[0-9]{{3}}", row["id"])
    assert re.fullmatch(r"[a-z][a-z0-9_]*", row["family"])
    assert isinstance(row["text"], str) and row["text"].strip()
    assert isinstance(row["criteria"], list) and row["criteria"]
    for item in row["criteria"]:
        assert isinstance(item, str) and item.strip()
    assert isinstance(row["parameters"], dict)
    assert row["intent"] in set(CATALOG["operations"]) | {
        "unaddressed", "unknown_command", "unsupported",
        "ambiguous", "multiple_tasks",
    }
    assert row["reason"] in CATALOG["reasons"][row["action"]]
    conditions = row["conditions"]
    policy = check_conditions(conditions)
    address = conditions["address"]
    if address == "other_command":
        assert re.match(r"/[a-z]+@other_bot\b", row["text"])
    if address == "group_message":
        assert not row["text"].startswith("/")
    if address in UNDIRECTED:
        assert row["action"] == "ignore" and row["intent"] == "unaddressed"
        assert row["route"] is row["operation"] is row["status"] is None
        assert not row["parameters"]
        return

    command = None
    if address == "own_command":
        token = row["text"].split()[0]
        assert re.fullmatch(r"/[a-z]+", token)
        command = token[1:]
        unknown = command not in CATALOG["commands"]
        assert unknown == (row["reason"] == "unknown_command")
    else:
        assert not row["text"].startswith("/")
    request = Request(row["text"], command=command, policy=policy)
    decision = RoutingDecision(
        action=RoutingAction(row["action"]),
        request_type=row["intent"],
        reason_code=row["reason"],
        route=Route(row["route"]) if row["route"] is not None else None,
        operation=row["operation"],
        parameters=row["parameters"],
    )
    if decision.action == RoutingAction.EXECUTE:
        check_execution(row, decision, request)
    else:
        assert row["status"] is None
        assert "injected_status" not in conditions


@pytest.mark.parametrize(
    "row",
    [pytest.param(row, id=row["id"]) for row in SPLITS["boundary"]
     if row["action"] == "limit"],
)
def test_limit_reason_has_matching_precondition(row: dict) -> None:
    profile = CATALOG["profile"] | row["conditions"]
    match row["reason"]:
        case "privacy":
            assert not profile["allow_external"]
        case "budget":
            bound = profile["llm_cost_bound_usd"]
            budget = Decimal(profile["max_cost_usd"])
            assert bound is None or Decimal(bound) > budget
        case "unavailable":
            service = CATALOG["operations"][row["intent"]]["route"]
            assert profile["unavailable"] in {row["intent"], service}
        case "deadline":
            assert profile["llm_expected_seconds"] > profile["timeout_seconds"]
        case _:
            pytest.fail(f"Unknown limit reason in {row['id']}")
