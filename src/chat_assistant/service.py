"""Execute one addressed request using its policy and one routing decision."""

import asyncio
import math
from collections.abc import Mapping
from contextlib import nullcontext
from dataclasses import dataclass, field, replace
from decimal import Decimal

import httpx

from chat_assistant.catalog import route_for, valid_parameters
from chat_assistant.clients.exchange import Frankfurter
from chat_assistant.clients.gemini import Gemini
from chat_assistant.clients.http import JsonClient
from chat_assistant.clients.llm import OpenRouter
from chat_assistant.clients.translate import MyMemory
from chat_assistant.clients.weather import OpenMeteo
from chat_assistant.contracts import (
    ProcessingResult, ProcessingStatus, Request, Route, RoutingAction, RoutingDecision, Usage,
)
from chat_assistant.handlers import Handler
from chat_assistant.handlers.api import ApiHandler
from chat_assistant.handlers.llm import LLMHandler
from chat_assistant.handlers.rules import RulesHandler, local_reply
from chat_assistant.hybrid import HybridRouter
from chat_assistant.intents import normalize
from chat_assistant.privacy import requires_local
from chat_assistant.router import HandlerProfile, Reliability, Router
from chat_assistant.settings import Settings


@dataclass(frozen=True)
class Outcome:
    decision: RoutingDecision
    text: str = field(repr=False)
    result: ProcessingResult | None
    elapsed_seconds: float


class AssistantService:
    def __init__(
        self, router: Router, handlers: Mapping[Route, Handler], timeout_seconds: float,
        max_external_requests: int = 4,
    ) -> None:
        self.router = router
        self.handlers = dict(handlers)
        self.timeout_seconds = timeout_seconds
        self.external_slots = asyncio.Semaphore(max_external_requests)

    async def process(self, request: Request) -> Outcome:
        loop = asyncio.get_running_loop()
        start = loop.time()
        limit = request.policy.timeout_seconds
        if limit is None:
            limit = self.timeout_seconds
        elif math.isfinite(limit):
            limit = min(limit, self.timeout_seconds)
        hybrid = isinstance(self.router, HybridRouter)
        if hybrid:
            request = self.router.prepare(request)
        policy = replace(request.policy, timeout_seconds=limit)
        decision = self.router.decide(replace(request, policy=policy))
        if decision.action != RoutingAction.EXECUTE:
            return Outcome(decision, local_reply(decision, hybrid=hybrid), None, loop.time() - start)
        result = await self._execute(request, decision, start + limit)
        return Outcome(decision, result.text, result, loop.time() - start)

    async def _execute(
        self, request: Request, decision: RoutingDecision, deadline: float,
    ) -> ProcessingResult:
        route, operation = decision.route, decision.operation
        local = Usage(external_calls=0)
        hybrid = isinstance(self.router, HybridRouter)
        if (
            route is None or operation is None
            or not valid_parameters(operation, decision.parameters, geocode=hybrid)
            or route_for(operation) != route
        ):
            return ProcessingResult(
                ProcessingStatus.INVALID_RESPONSE,
                "Недопустимые параметры операции.", usage=local,
            )
        if route != Route.RULES and (
            not request.policy.allow_external
            or requires_local(normalize(request.text), request.text)
        ):
            return ProcessingResult(
                ProcessingStatus.ACCESS_DENIED, "Внешняя передача запрещена.", usage=local,
            )
        remaining = deadline - asyncio.get_running_loop().time()
        if remaining <= 0:
            return ProcessingResult(
                ProcessingStatus.TIMEOUT, "Время запроса истекло.", usage=local,
            )
        waiting = route != Route.RULES
        slot = self.external_slots if waiting else nullcontext()
        try:
            async with asyncio.timeout_at(deadline):
                async with slot:
                    remaining = deadline - asyncio.get_running_loop().time()
                    if remaining <= 0:
                        raise TimeoutError
                    waiting = False
                    return await self.handlers[route].handle(
                        operation, decision.parameters, remaining_seconds=remaining,
                    )
        except TimeoutError:
            return ProcessingResult(
                ProcessingStatus.TIMEOUT, "Время запроса истекло.",
                usage=local if waiting else None,
            )


def build_service(
    settings: Settings, client: httpx.AsyncClient, *, hybrid: bool = False, bot_username: str = "имя_бота",
) -> AssistantService:
    http = JsonClient(client, settings.network_timeout_seconds)
    if settings.llm_provider == "gemini":
        provider = Gemini(http, settings)
        # Google's request has no price ceiling. A hard budget needs a known bound.
        cost_bound = None
    else:
        provider = OpenRouter(http, settings)
        cost_bound = Decimal(0) if provider.available else None
    llm = HandlerProfile(
        provider.available, Reliability.GENERATIVE,
        cost_bound,
    )
    profiles = {
        "explain": llm, "generate": llm, "answer": llm,
        "translate": HandlerProfile(True, Reliability.DOMAIN_SOURCE, Decimal(0)),
        "byn_rate": HandlerProfile(settings.rate_enabled, Reliability.DOMAIN_SOURCE, Decimal(0)),
        "weather": HandlerProfile(settings.weather_enabled, Reliability.DOMAIN_SOURCE, Decimal(0)),
        "rate": HandlerProfile(settings.rate_enabled, Reliability.DOMAIN_SOURCE, Decimal(0)),
    }
    handlers: dict[Route, Handler] = {
        Route.RULES: RulesHandler(hybrid=hybrid, username=bot_username), Route.LLM: LLMHandler(provider),
        Route.API: ApiHandler(OpenMeteo(http), Frankfurter(http), MyMemory(http), geocode=hybrid),
    }
    return AssistantService(
        (HybridRouter if hybrid else Router)(profiles), handlers, settings.request_timeout_seconds, settings.max_external_requests,
    )
