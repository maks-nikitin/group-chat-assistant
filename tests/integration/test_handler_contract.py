import asyncio
from collections.abc import Mapping

from chat_assistant.contracts import (
    ParameterValue,
    ProcessingResult,
    ProcessingStatus,
    Route,
    RoutingAction,
    RoutingDecision,
    Usage,
)
from chat_assistant.handlers import Handler


class StubHandler:
    async def handle(
        self,
        operation: str,
        parameters: Mapping[str, ParameterValue],
        *,
        remaining_seconds: float,
    ) -> ProcessingResult:
        assert operation == "help"
        assert not parameters
        assert remaining_seconds == 1
        return ProcessingResult(
            status=ProcessingStatus.SUCCESS,
            text="Справка",
            usage=Usage(external_calls=0),
        )


def test_handler_accepts_arguments_from_decision() -> None:
    decision = RoutingDecision(
        RoutingAction.EXECUTE, "help", "known_command", Route.RULES, "help"
    )
    assert decision.operation is not None
    handler: Handler = StubHandler()

    result = asyncio.run(
        handler.handle(
            decision.operation, decision.parameters, remaining_seconds=1
        )
    )

    assert result.status == ProcessingStatus.SUCCESS
    assert result.text == "Справка"
    assert result.usage == Usage(external_calls=0)
