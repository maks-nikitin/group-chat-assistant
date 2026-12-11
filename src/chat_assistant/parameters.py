"""Extract arguments from normalized Russian text using catalog domains."""

import re

from chat_assistant.catalog import CITIES, CURRENCIES

_CITY_FORMS = {
    "Гродно": r"гродно",
    "Минск": r"минск(?:а|у|е|ом)?",
    "Брест": r"брест(?:а|у|е|ом)?",
    "Витебск": r"витебск(?:а|у|е|ом)?",
}
_CURRENCY_FORMS = {
    "USD": (
        r"(?:американск\w* )?доллар(?:а|у|е|ом|ы|ов|ах|ами)?(?: сша)?"
    ),
    "GBP": (
        r"(?:британск\w* )?фунт(?:а|у|е|ом|ы|ов|ах|ами)?(?: стерлингов)?"
    ),
    "EUR": r"евро",
}
_FOREIGN_CURRENCY = re.compile(
    r"\b(?:рубл\w*|рубель|юан\w*|иен\w*|йен\w*|франк\w*|тенге|крон\w*|"
    r"гривн\w*|лир[ауы]|злот\w*|динар\w*|песо|талер\w*|[a-z]{3})\b"
)
_NON_US_DOLLAR = re.compile(
    r"\b(?:(?:канадск|австралийск|гонконгск|новозеландск)\w* доллар|"
    r"доллар\w* (?:канад|австрали|гонконг|новой зеландии))"
)


def _domain_pattern(
    domain: tuple[str, ...], forms: dict[str, str]
) -> re.Pattern[str]:
    # A named capture identifies the canonical value even for an inflection.
    variants = [f"(?P<{key}>{forms[key]}|{key.casefold()})" for key in domain]
    return re.compile(r"\b(?:" + "|".join(variants) + r")\b")


_CITY = _domain_pattern(CITIES, _CITY_FORMS)
_CURRENCY = _domain_pattern(CURRENCIES, _CURRENCY_FORMS)


def mentions_currency(text: str) -> bool:
    return bool(_CURRENCY.search(text) or _FOREIGN_CURRENCY.search(text))


def weather_parameters(text: str, command: bool) -> dict[str, str] | str:
    cities = {match.lastgroup for match in _CITY.finditer(text)}
    if len(cities) > 1:
        return "multiple_tasks"
    # Check location slots only after removing temporal/purpose modifiers.
    rest = _CITY.sub("#", text)
    rest = re.sub(
        r"\b(?:в (?:эту минуту|данный момент|настоящее время|градусах|сеть)|"
        r"для (?:поездки|выезда|прогулки))\b", "", rest,
    ).strip()
    unknown_place = re.search(
        r"\b(?:в|из|для) (?!город[ае]?(?: #|$)|моем\b|нашем\b)\w+",
        rest,
    )
    if unknown_place:
        return "unsupported_parameter"
    if not cities:
        bare_place = re.fullmatch(
            r"(?:погода|температура) (?!сейчас$|воздуха$|сегодня$|пожалуйста$)\w+", text
        )
        if (command and text) or bare_place:
            return "unsupported_parameter"
        return "missing_parameter"
    if re.search(r"# (?:или|и) (?:в )?\w+", rest):
        return "multiple_tasks"
    if command and not re.fullmatch(
        r"(?:(?:в|для) )?(?:город[ае]? )?#", rest
    ):
        return "unsupported_parameter"
    city = cities.pop()
    assert city is not None
    return {"city": city}


def rate_parameters(text: str, command: bool) -> dict[str, str] | str:
    matches = list(_CURRENCY.finditer(text))
    rest = _CURRENCY.sub("валюта", text)
    if _FOREIGN_CURRENCY.search(rest) or _NON_US_DOLLAR.search(text):
        return "unsupported_parameter"
    if command and set(rest.split()) - {
        "валюта", "к", "в", "за", "из", "на", "один", "одну", "1"
    }:
        return "unsupported_parameter"
    if len(matches) > 2:
        return "multiple_tasks"
    if any(number != "1" for number in re.findall(r"\b\d+\b", text)):
        return "unsupported_parameter"
    if len(matches) < 2:
        # An explicit second slot outside the domain differs from no slot.
        if re.search(r"валюта (?:к|в) (?!валюта)\w+|\b\w+ к валюта", rest):
            return "unsupported_parameter"
        return "missing_parameter"
    first, second = matches
    base, quote = first.lastgroup, second.lastgroup
    assert base is not None and quote is not None
    if base == quote:
        return "unsupported_parameter"
    # The amount in «сколько долларов за один евро» or «сколько долларов
    # стоит евро» is requested in the first (quote) currency.
    separator = text[first.end():second.start()]
    if re.fullmatch(r"\s*(?:и|или)\s*", separator):
        return "ambiguous_goal"
    if re.search(r"\b(?:за|стоит|в одном|в одной|в 1)\b", separator) or re.search(
        r"\bв\s*$", text[:first.start()]
    ):
        base, quote = quote, base
    return {"base": base, "quote": quote}
