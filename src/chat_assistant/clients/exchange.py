from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from chat_assistant.catalog import valid_parameters
from chat_assistant.clients.http import JsonClient, number


@dataclass(frozen=True)
class ExchangeRate:
    base: str
    quote: str
    value: Decimal
    publication: date


class Frankfurter:
    source = "ECB (Frankfurter)"

    def __init__(self, http: JsonClient) -> None:
        self.http = http

    async def latest(self, base: str, quote: str, seconds: float) -> ExchangeRate:
        if not valid_parameters("rate", {"base": base, "quote": quote}):
            raise ValueError("Unsupported currency pair.")

        def parse(data: dict) -> ExchangeRate:
            value = number(data["rate"])
            if data["base"] != base or data["quote"] != quote or value <= 0:
                raise ValueError("Unexpected pair or nonpositive rate.")
            return ExchangeRate(base, quote, value, date.fromisoformat(data["date"]))

        return await self.http.fetch(
            "GET", f"https://api.frankfurter.dev/v2/providers/ecb/rate/"
            f"{base.lower()}/{quote.lower()}", parse, seconds,
        )
