from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from functools import partial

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


@dataclass(frozen=True)
class Place:
    name: str
    latitude: Decimal
    longitude: Decimal
    timezone: str


def _place(data: dict) -> Place | None:
    matches = data.get("results", [])
    if not isinstance(matches, list):
        raise ValueError("Invalid geocoding results.")
    if not matches:
        return None
    first = matches[0]
    name = first["name"]
    country = first.get("country", "")
    zone = first.get("timezone", "auto")
    if not isinstance(name, str) or not name.strip() or not isinstance(country, str):
        raise ValueError("Invalid place name.")
    if not isinstance(zone, str) or not zone.strip():
        raise ValueError("Invalid time zone.")
    lat, lon = number(first["latitude"]), number(first["longitude"])
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise ValueError("Invalid coordinates.")
    return Place(f"{name}, {country}" if country else name, lat, lon, zone)


def _temperature(data: dict, *, expected_zone: str | None) -> Temperature:
    current = data["current"]
    unit = data["current_units"]["temperature_2m"]
    timestamp = current["time"]
    zone = data["timezone"]
    if unit != "°C" or not isinstance(zone, str) or not zone:
        raise ValueError("Missing unit or time zone.")
    if expected_zone is not None and zone != expected_zone:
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
        return await self._forecast(latitude, longitude, "Europe/Minsk", seconds,
                                    expected_zone="Europe/Minsk")

    async def find(self, name: str, seconds: float) -> Place | None:
        return await self.http.fetch(
            "GET", "https://geocoding-api.open-meteo.com/v1/search", _place, seconds,
            params={"name": name, "count": "1", "language": "ru"},
        )

    async def current_at(self, place: Place, seconds: float) -> Temperature:
        return await self._forecast(
            str(place.latitude), str(place.longitude), place.timezone, seconds
        )

    async def _forecast(
        self, latitude: str, longitude: str, zone: str, seconds: float,
        *, expected_zone: str | None = None,
    ) -> Temperature:
        return await self.http.fetch(
            "GET", "https://api.open-meteo.com/v1/forecast",
            partial(_temperature, expected_zone=expected_zone), seconds,
            params={"latitude": latitude, "longitude": longitude,
                    "current": "temperature_2m", "timezone": zone},
        )
