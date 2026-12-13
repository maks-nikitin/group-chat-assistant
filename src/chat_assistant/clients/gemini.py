"""Gemini Developer API through Google's OpenAI-compatible chat endpoint."""

from functools import partial

from chat_assistant.clients.http import JsonClient, ServiceError
from chat_assistant.clients.llm import parse_completion
from chat_assistant.contracts import ProcessingResult, ProcessingStatus, Usage
from chat_assistant.settings import Settings

MODEL = "gemini-3.5-flash-lite"
ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"


class Gemini:
    def __init__(self, http: JsonClient, settings: Settings) -> None:
        self.http = http
        self.key = settings.gemini_api_key
        self.max_tokens = settings.llm_max_tokens
        self.available = bool(
            settings.llm_enabled and self.key and self.key.get_secret_value().strip()
        )

    async def generate(
        self, system: str, text: str, remaining_seconds: float
    ) -> ProcessingResult:
        if not self.available or self.key is None:
            return ServiceError(
                ProcessingStatus.UNAVAILABLE, Usage(external_calls=0)
            ).result(MODEL)
        try:
            return await self.http.fetch(
                "POST", ENDPOINT,
                partial(parse_completion, accepted_models=(MODEL, f"models/{MODEL}")),
                remaining_seconds,
                headers={"Authorization": f"Bearer {self.key.get_secret_value()}"},
                body={
                    "model": MODEL, "max_tokens": self.max_tokens,
                    "messages": [
                        {"role": "system", "content": system},
                        {"role": "user", "content": text},
                    ],
                },
            )
        except ServiceError as error:
            return error.result(MODEL)
