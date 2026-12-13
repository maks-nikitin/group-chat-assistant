from functools import partial
from typing import Protocol

from chat_assistant.clients.http import JsonClient, ServiceError, number
from chat_assistant.contracts import ProcessingResult, ProcessingStatus, Usage
from chat_assistant.settings import FREE_MODEL, OPENROUTER_URL, Settings


class LLMProvider(Protocol):
    async def generate(
        self, system: str, text: str, remaining_seconds: float
    ) -> ProcessingResult: ...


def _usage(data: dict | None) -> Usage:
    if data is None:
        return Usage(external_calls=1)
    if not isinstance(data, dict):
        raise ValueError("Invalid usage.")
    counts = [data.get(key) for key in ("prompt_tokens", "completion_tokens")]
    if any(n is not None and (type(n) is not int or n < 0) for n in counts):
        raise ValueError("Invalid token count.")
    cost = data.get("cost")
    if cost is not None:
        cost = number(cost)
        if cost < 0:
            raise ValueError("Invalid cost.")
    return Usage(
        external_calls=1, input_tokens=counts[0], output_tokens=counts[1],
        cost_amount=cost, currency="USD" if cost is not None else None,
        cost_basis="provider" if cost is not None else None,
    )


def parse_completion(data: dict, *, accepted_models: tuple[str, ...]) -> ProcessingResult:
    usage = _usage(data.get("usage"))
    error = data.get("error")
    if isinstance(error, dict) and type(error.get("code")) is int:
        raise ServiceError.from_status(error["code"], usage)
    if error is not None:
        raise ServiceError(ProcessingStatus.INVALID_RESPONSE, usage)
    model = data.get("model")
    if model not in accepted_models:
        raise ServiceError(ProcessingStatus.INVALID_RESPONSE, usage)
    choices = data.get("choices")
    first = choices[0] if isinstance(choices, list) and choices else None
    message = first.get("message") if isinstance(first, dict) else None
    content = message.get("content") if isinstance(message, dict) else None
    if (
        not isinstance(content, str) or not content.strip() or first.get("error")
        or message.get("role", "assistant") != "assistant"
        or first.get("finish_reason") == "error"
    ):
        raise ServiceError(ProcessingStatus.INVALID_RESPONSE, usage)
    return ProcessingResult(ProcessingStatus.SUCCESS, content.strip(), model, usage=usage)


class OpenRouter:
    def __init__(self, http: JsonClient, settings: Settings) -> None:
        self.http = http
        self.key = settings.llm_api_key
        self.model = settings.llm_model
        self.base_url = str(settings.llm_base_url).removesuffix("/")
        self.max_tokens = settings.llm_max_tokens
        self.available = bool(
            settings.llm_enabled and self.key and self.key.get_secret_value().strip()
            and self.model == FREE_MODEL and self.base_url == OPENROUTER_URL
        )

    async def generate(
        self, system: str, text: str, remaining_seconds: float
    ) -> ProcessingResult:
        if not self.available or self.key is None:
            return ServiceError(
                ProcessingStatus.UNAVAILABLE, Usage(external_calls=0)
            ).result("OpenRouter")
        body = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": text},
            ],
            "max_tokens": self.max_tokens,
            "provider": {
                "allow_fallbacks": False,
                "max_price": {"prompt": 0, "completion": 0, "request": 0},
            },
        }
        try:
            return await self.http.fetch(
                "POST", f"{self.base_url}/chat/completions",
                partial(parse_completion, accepted_models=(FREE_MODEL, FREE_MODEL.removesuffix(":free"))),
                remaining_seconds, body=body,
                headers={"Authorization": f"Bearer {self.key.get_secret_value()}"},
            )
        except ServiceError as error:
            return error.result(FREE_MODEL)
