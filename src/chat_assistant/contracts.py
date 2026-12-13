from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from types import MappingProxyType

ParameterValue = str | int | float | bool


class Route(StrEnum):
    RULES = "RULES"
    LLM = "LLM"
    API = "API"


class RoutingAction(StrEnum):
    EXECUTE = "execute"
    CLARIFY = "clarify"
    REJECT = "reject"
    LIMIT = "limit"


class ProcessingStatus(StrEnum):
    SUCCESS = "success"
    NEEDS_CLARIFICATION = "needs_clarification"
    TIMEOUT = "timeout"
    ACCESS_DENIED = "access_denied"
    RATE_LIMITED = "rate_limited"
    INVALID_RESPONSE = "invalid_response"
    UNAVAILABLE = "unavailable"


@dataclass(frozen=True, slots=True)
class RequestPolicy:
    allow_external: bool = False
    timeout_seconds: float | None = None
    max_cost: Decimal | None = None
    cost_currency: str | None = None


@dataclass(frozen=True, slots=True)
class Request:
    text: str = field(repr=False)
    command: str | None = None
    policy: RequestPolicy = field(default_factory=RequestPolicy)


@dataclass(frozen=True, slots=True)
class RoutingDecision:
    action: RoutingAction
    request_type: str
    reason_code: str
    route: Route | None = None
    operation: str | None = None
    parameters: Mapping[str, ParameterValue] = field(
        default_factory=dict, repr=False
    )

    def __post_init__(self) -> None:
        if not self.request_type.strip() or not self.reason_code.strip():
            raise ValueError("Decision needs a request type and reason code.")

        has_operation = bool(self.operation and self.operation.strip())
        if self.action == RoutingAction.EXECUTE:
            if self.route is None or not has_operation:
                raise ValueError("Execution needs a route and an operation.")
        elif (
            self.route is not None
            or self.operation is not None
            or self.parameters
        ):
            raise ValueError("Only execution may carry handler arguments.")

        # Keep the approved arguments independent of the caller's dictionary.
        parameters = MappingProxyType(dict(self.parameters))
        object.__setattr__(self, "parameters", parameters)


@dataclass(frozen=True, slots=True)
class Usage:
    external_calls: int | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    cost_amount: Decimal | None = None
    currency: str | None = None
    cost_basis: str | None = None


@dataclass(frozen=True, slots=True)
class ProcessingResult:
    status: ProcessingStatus
    text: str = field(repr=False)
    source: str | None = None
    source_time: date | datetime | None = None
    usage: Usage | None = None
