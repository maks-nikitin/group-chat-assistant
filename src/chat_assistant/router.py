"""Select one handler for an addressed request, without invoking it."""

import math
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
from enum import IntEnum

from chat_assistant.catalog import OPERATIONS, REASONS, route_for, valid_parameters
from chat_assistant.contracts import (
    Request, RequestPolicy, Route, RoutingAction, RoutingDecision,
)
from chat_assistant.intents import Intent, classify, normalize, request_payload
from chat_assistant.privacy import requires_local

POLICY_VERSION = 1


class Reliability(IntEnum):
    GENERATIVE = 1
    DOMAIN_SOURCE = 2
    EXACT_RULE = 3


@dataclass(frozen=True, slots=True)
class HandlerProfile:
    """Pre-call settings. A calibrated latency can cite its measurement run."""

    available: bool
    reliability: Reliability
    cost_bound_usd: Decimal | None
    expected_seconds: float | None = None
    latency_source: str = "configured"

    def __post_init__(self) -> None:
        cost = self.cost_bound_usd
        if cost is not None and (not cost.is_finite() or cost < 0):
            raise ValueError("Cost bound must be finite and nonnegative.")
        seconds = self.expected_seconds
        if seconds is not None and (not math.isfinite(seconds) or seconds < 0):
            raise ValueError("Expected latency must be finite and nonnegative.")


# Routing models eligibility. These settings neither contact nor probe clients.
_DEFAULT_BY_ROUTE = {
    Route.RULES: HandlerProfile(True, Reliability.EXACT_RULE, Decimal(0)),
    Route.API: HandlerProfile(True, Reliability.DOMAIN_SOURCE, Decimal(0)),
    Route.LLM: HandlerProfile(True, Reliability.GENERATIVE, None),
}
_TIE_ORDER = {Route.RULES: 0, Route.API: 1, Route.LLM: 2}
_LIMIT_ORDER = ("privacy", "unavailable", "budget", "deadline")
_EXECUTE_REASON = {
    "help": "known_command", "faq": "known_faq", "explain": "explanation",
    "generate": "composition", "weather": "current_data", "rate": "current_data",
}


def _local(name: str, reason: str) -> RoutingDecision:
    action = next(action for action, codes in REASONS.items() if reason in codes)
    return RoutingDecision(RoutingAction(action), name, reason)


def _limit(
    route: Route, profile: HandlerProfile, policy: RequestPolicy, private: bool
) -> str | None:
    if route != Route.RULES and private:
        return "privacy"
    if not profile.available:
        return "unavailable"
    budget = policy.max_cost
    cost = profile.cost_bound_usd
    if budget is not None and (
        not budget.is_finite() or budget < 0 or cost is None
        or (cost > 0 and policy.cost_currency != "USD") or cost > budget
    ):
        return "budget"
    deadline = policy.timeout_seconds
    estimate = profile.expected_seconds
    if deadline is not None and (
        not math.isfinite(deadline) or deadline <= 0
        or (estimate is not None and estimate > deadline)
    ):
        return "deadline"
    return None


class Router:
    def __init__(self, profiles: Mapping[str, HandlerProfile] | None = None) -> None:
        self.profiles = {op: _DEFAULT_BY_ROUTE[route_for(op)] for op in OPERATIONS}
        if profiles:
            if profiles.keys() - OPERATIONS.keys():
                raise ValueError("Unknown operation profile.")
            self.profiles.update(profiles)

    def decide(self, request: Request) -> RoutingDecision:
        intent = classify(request)
        if intent.issue:
            return _local(intent.name, intent.issue)
        candidates = [intent]
        if (
            intent.name == "faq"
            and intent.parameters["topic"] in {"rate_direction", "rate_date"}
        ):
            # A model can explain publication dates or currency conventions.
            # It cannot infer this assistant's configuration from a question.
            candidates.append(Intent("explain", {"text": request_payload(request)}))
        private = (
            not request.policy.allow_external
            or requires_local(normalize(request.text), request.text)
        )
        allowed = []
        blocked = set()
        for candidate in candidates:
            route = route_for(candidate.name)
            profile = self.profiles[candidate.name]
            reason = _limit(route, profile, request.policy, private)
            if reason:
                blocked.add(reason)
                continue
            cost = profile.cost_bound_usd
            seconds = profile.expected_seconds
            priority = (
                -profile.reliability,
                cost if cost is not None else Decimal("Infinity"),
                seconds if seconds is not None else math.inf,
                _TIE_ORDER[route],
            )
            allowed.append((priority, candidate))
        if not allowed:
            reason = next(reason for reason in _LIMIT_ORDER if reason in blocked)
            return _local(intent.name, reason)
        _, selected = min(allowed, key=lambda item: item[0])
        if not valid_parameters(selected.name, selected.parameters):
            raise ValueError("Classifier produced arguments outside the catalog.")
        return RoutingDecision(
            RoutingAction.EXECUTE, selected.name, _EXECUTE_REASON[selected.name],
            route_for(selected.name), selected.name, selected.parameters,
        )
