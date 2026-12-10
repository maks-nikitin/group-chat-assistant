from collections.abc import Mapping
from typing import Protocol

from chat_assistant.contracts import ParameterValue, ProcessingResult


class Handler(Protocol):
    """Common contract for RULES, LLM and API operations."""

    async def handle(
        self,
        operation: str,
        parameters: Mapping[str, ParameterValue],
        *,
        remaining_seconds: float,
    ) -> ProcessingResult:
        ...
