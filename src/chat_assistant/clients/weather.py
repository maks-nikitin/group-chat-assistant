from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from chat_assistant.clients.http import JsonClient, number

_COORDINATES = {
    "Гродно": ("53.6694", "23.8131"),
    "Минск": ("53.9006", "27.5590"),
    "Брест": ("52.0976", "23.7341"),
    "Витебск": ("55.1904", "30.2049"),
}


@dataclass(frozen=True)
class Temperature:
    value: Decimal
    unit: str
    local_time: datetime


def _temperature(data: dict) -> Temperature:
    current = data["current"]
    unit = data["current_units"]["temperature_2m"]
    timestamp = current["time"]
    if unit != "°C" or data["timezone"] != "Europe/Minsk":
        raise ValueError("Unexpected unit or time zone.")
    if not isinstance(timestamp, str) or "T" not in timestamp:
        raise ValueError("Expected a local timestamp.")
    local_time = datetime.fromisoformat(timestamp)
    offset = data["utc_offset_seconds"]
    if local_time.tzinfo is not None or type(offset) is not int or abs(offset) >= 86400:
        raise ValueError("Invalid local time or UTC offset.")
    local_time = local_time.replace(tzinfo=timezone(timedelta(seconds=offset)))
    return Temperature(number(current["temperature_2m"]), unit, local_time)


class OpenMeteo:
    source = "Open-Meteo"

    def __init__(self, http: JsonClient) -> None:
        self.http = http

    async def current(self, city: str, seconds: float) -> Temperature:
        latitude, longitude = _COORDINATES[city]
        return await self.http.fetch(
            "GET", "https://api.open-meteo.com/v1/forecast", _temperature, seconds,
            params={"latitude": latitude, "longitude": longitude,
                    "current": "temperature_2m", "timezone": "Europe/Minsk"},
        )
