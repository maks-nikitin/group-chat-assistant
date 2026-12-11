"""Capability domains shared by classification, routing and local replies."""

import json
import sysconfig
from collections.abc import Mapping
from pathlib import Path

from chat_assistant.contracts import ParameterValue, Route

# An editable installation uses the frozen file in the checkout. A wheel
# installs that same file as data, without shipping any scenario messages.
_source = Path(__file__).resolve().parents[2] / "experiments/scenarios/catalog.json"
_installed = Path(sysconfig.get_path("data")) / "share/chat-assistant/catalog.json"
_catalog = json.loads((_source if _source.is_file() else _installed).read_text("utf-8"))

COMMANDS: dict[str, str | None] = _catalog["commands"]
OPERATIONS = _catalog["operations"]
FAQ_TOPICS = tuple(_catalog["faq_topics"])
CITIES = tuple(_catalog["cities"])
CURRENCIES = tuple(_catalog["currencies"])
REASONS = _catalog["reasons"]
SCENARIO_PROFILE = _catalog["profile"]


def route_for(operation: str) -> Route:
    return Route(OPERATIONS[operation]["route"])


def valid_parameters(operation: str, parameters: Mapping[str, ParameterValue]) -> bool:
    if operation not in OPERATIONS:
        return False
    schema = OPERATIONS[operation]["parameters"]
    if parameters.keys() != schema.keys():
        return False
    for name, domain in schema.items():
        value = parameters[name]
        if not isinstance(value, str) or not value.strip():
            return False
        if domain != "request_text" and value not in _catalog[domain]:
            return False
    return operation != "rate" or parameters["base"] != parameters["quote"]
