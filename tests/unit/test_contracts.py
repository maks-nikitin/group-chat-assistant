import pytest

from chat_assistant.contracts import (
    Request,
    Route,
    RoutingAction,
    RoutingDecision,
)


def test_request_keeps_original_text_with_local_policy_by_default() -> None:
    original_text = "Почему в Гродно туман?"
    request = Request(text=original_text, command="ask")

    assert request.text == original_text
    assert not request.policy.allow_external
    assert request.text not in repr(request)


def test_execution_decision_copies_parameters() -> None:
    parameters = {"city": "Гродно"}
    decision = RoutingDecision(
        action=RoutingAction.EXECUTE,
        request_type="weather",
        reason_code="fresh_data_required",
        route=Route.API,
        operation="weather",
        parameters=parameters,
    )
    parameters["city"] = "Минск"

    assert decision.parameters == {"city": "Гродно"}


@pytest.mark.parametrize(
    "action",
    [RoutingAction.CLARIFY, RoutingAction.REJECT, RoutingAction.LIMIT],
)
def test_local_decision_has_no_arguments(action: RoutingAction) -> None:
    decision = RoutingDecision(action, "weather", "city_missing")

    assert decision.route is None
    assert decision.operation is None
    assert not decision.parameters


@pytest.mark.parametrize(
    "route, operation", [(None, "weather"), (Route.API, None)]
)
def test_execution_requires_route_and_operation(
    route: Route | None, operation: str | None
) -> None:
    with pytest.raises(ValueError, match="route and an operation"):
        RoutingDecision(
            RoutingAction.EXECUTE, "weather", "fresh", route, operation
        )


def test_local_decision_rejects_handler_arguments() -> None:
    with pytest.raises(ValueError, match="Only execution"):
        RoutingDecision(
            RoutingAction.CLARIFY, "weather", "city_missing", Route.API
        )


def test_decision_requires_a_reason_code() -> None:
    with pytest.raises(ValueError, match="reason code"):
        RoutingDecision(RoutingAction.CLARIFY, "weather", " ")
