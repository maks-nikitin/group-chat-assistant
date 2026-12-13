"""Read a place name from a current-weather question, before any network call."""

import re
from functools import lru_cache

from pymorphy3 import MorphAnalyzer

_WORD = r"[^\W\d_]+(?:[-'’][^\W\d_]+)*"
_NAME = re.compile(rf"{_WORD}(?: {_WORD}){{0,7}}")
_LOCATION = re.compile(r"\b(в|во|для)\s+(?:город[ае]\s+)?", re.I)
_WEATHER = re.compile(r"\b(?:погод[ау]|температур[ау](?: воздуха)?)\b", re.I)
_END = re.compile(
    r"[,;:?!\.\n]|\b(?:сейчас|сегодня|пожалуйста|какая|какую|сколько|холодно|"
    r"тепло|жарко|на улице|на сегодня|в эту минуту|там|уже|мой|моя|мне|у меня|я|мы|где|если|чтобы|потому)\b", re.I,
)


def valid_city(name: str) -> bool:
    return len(name) <= 100 and _NAME.fullmatch(name) is not None


@lru_cache(maxsize=1)
def _morph() -> MorphAnalyzer:
    return MorphAnalyzer()


def _nominative(word: str, cases: set[str]) -> str:
    if not re.search("[а-яё]", word, re.I):
        return word
    parses = [p for p in _morph().parse(word) if p.tag.case in cases]
    # Prefer a dictionary toponym to a homonym (e.g. the name Лида).
    parses.sort(key=lambda p: "Geox" not in p.tag)
    for parse in parses:
        if parse.tag.POS in {"NOUN", "ADJF"} and (form := parse.inflect({"nomn"})):
            return re.sub(
                r"[^-]+", lambda m: m[0] if m[0] in {"на", "де"} else m[0].capitalize(),
                form.word,
            )
    return word


def city_parameters(payload: str, *, command: bool) -> dict[str, str] | str:
    text = re.sub(r"\bв (?:эту минуту|данный момент|настоящее время)\b", "", payload,
                  flags=re.I)
    locations = list(_LOCATION.finditer(text))
    if len(locations) > 1:
        return "multiple_tasks"
    if locations:
        location = locations[0]
        tail = text[location.end():]
    elif command:
        tail = text
    elif weather := _WEATHER.search(text):
        tail = text[weather.end():]
    else:
        return "missing_parameter"

    tail = re.sub(r"^\s*[:—–-]\s*", "", tail)
    tail = re.sub(r"^\s*(?:сейчас|сегодня|пожалуйста)\b\s*", "", tail, flags=re.I)
    name = _END.split(tail, maxsplit=1)[0].strip(" «»\"\t")
    name = " ".join(name.split())
    if re.search(r"\b(?:и|или)\b", name, re.I):
        return "multiple_tasks"
    if (not valid_city(name) or re.search(
        r"\b(?:город[ае]?|мо[её]м|нашем|здесь|воздуха|будет|улице|там|тамошняя)\b",
        name, re.I,
    )):
        return "missing_parameter"
    if locations:
        cases = {"gent"} if location[1].casefold() == "для" else {"loct", "loc2"}
        name = " ".join(_nominative(word, cases) for word in name.split())
    return {"city": name}
