"""Three-stage routing: rules, then a classifier, then the LLM by default.

The regex router stays unchanged in router.py and serves as the baseline.
"""

import re
from dataclasses import replace

from chat_assistant import ml
from chat_assistant.catalog import route_for, valid_parameters
from chat_assistant.city import city_parameters
from chat_assistant.contracts import Request, RoutingAction, RoutingDecision
from chat_assistant.intents import Intent, classify, normalize, request_payload
from chat_assistant.parameters import rate_parameters
from chat_assistant.privacy import requires_local, without_privacy_directives
from chat_assistant.router import Router, _limit, _local

THRESHOLD = 0.5
_USERNAME = re.compile(r"(?<![\w/.])@[A-Za-z][A-Za-z0-9_]{3,}\b")
_GREETING = re.compile(
    r"(?:всем )?(?:привет(?:ик)?|здравствуйте|здравствуй|доброе утро|добрый день|"
    r"добрый вечер|спасибо(?: большое)?)(?: всем| бот)?"
)
_LANGUAGES = {
    "английск": "en", "русск": "ru", "белорусск": "be", "немецк": "de",
    "французск": "fr", "польск": "pl", "испанск": "es", "китайск": "zh",
}
_TRANSLATE = re.compile(
    r"^\s*(?:/translate(?:@\w+)?|переведи(?:те)?)\s+(?:мне\s+)?(?:на\s+)?"
    r"(" + "|".join(_LANGUAGES) + r")\w*(?:\s+язык)?"
    r"(?:\s+(?:фразу|текст|предложение|слово))?\s*[:—–-]?\s+(.+)$",
    re.IGNORECASE | re.DOTALL,
)
_TRANSLATE_LIMIT_BYTES = 500
_RUBLE = re.compile(r"\b(?:рубл\w*|byn)\b")
_BYN_CURRENCIES = {
    "USD": r"\b(?:доллар\w*|бакс\w*|usd)\b", "EUR": r"\b(?:евро|eur)\b",
    "RUB": r"\b(?:российск\w*|rub)\b", "PLN": r"\b(?:злот\w*|pln)\b",
    "CNY": r"\b(?:юан\w*|cny)\b",
}
_RATE_WORDS = re.compile(r"\b(?:курс\w*|сколько|почем|стоит|котиров\w*|byn)\b")
# A forecast or a past rate must never be answered with the current value.
_OTHER_TIME = re.compile(
    r"\b(?:завтра|послезавтра|вчера|прогноз\w*|недел\w*|месяц\w*|будет|был\w?|"
    r"понедельник\w*|вторник\w*|четверг\w*|выходны\w*)\b"
)


def _byn_currency(text: str) -> str | None:
    """Recognise a current rate against the Belarusian ruble."""
    if _OTHER_TIME.search(text) or not _RATE_WORDS.search(text):
        return None
    found = [code for code, pattern in _BYN_CURRENCIES.items() if re.search(pattern, text)]
    # «российский рубль» names one currency; a bare «рубль» means BYN.
    if len(found) == 1 and (_RUBLE.search(text) or re.search(r"\bкурс\w*\b", text)):
        return found[0]
    return None


class HybridRouter(Router):
    def prepare(self, request: Request) -> Request:
        """Hide usernames instead of refusing the whole request."""
        command = re.match(r"\s*/\w+(?:@\w+)?", request.text)
        head = command[0] if command else ""
        tail = _USERNAME.sub("участник", request.text[len(head):])
        return replace(request, text=head + tail)

    def decide(self, request: Request) -> RoutingDecision:
        request = self.prepare(request)
        payload = request_payload(request).strip()
        text = without_privacy_directives(normalize(payload))
        command = (request.command or "").casefold()

        translation = _TRANSLATE.match(request.text)
        if translation:
            body = translation[2].strip()
            if len(body.encode()) <= _TRANSLATE_LIMIT_BYTES:
                target = _LANGUAGES[translation[1].casefold()]
                return self._run(request, "translate", {"text": body, "target": target})
            return self._run(request, "answer", {"text": payload})

        if command in {"", "rate"} and (currency := _byn_currency(text)):
            return self._run(request, "byn_rate", {"currency": currency})

        if not command and _GREETING.fullmatch(text):
            return self._run(request, "greet", {})

        intent = classify(request)
        if intent.name == "weather":
            if _OTHER_TIME.search(text):
                return _local("unsupported", "unsupported_operation")
            is_command = command == "weather" or bool(
                re.match(r"\s*/weather\b", request.text, re.I)
            )
            return self._api(request, "weather", city_parameters(payload, command=is_command))
        if intent.issue not in {"ambiguous_goal", "unsupported_operation"}:
            return super().decide(request)
        if not text or (command and command != "ask"):
            return super().decide(request)
        if _OTHER_TIME.search(text) and re.search(r"погод|температур|курс|дожд|прогноз", text):
            return super().decide(request)

        label, probability = ml.predict(text)
        if label == "action" and probability >= THRESHOLD:
            return _local("unsupported", "unsupported_operation")
        if label == "weather" and probability >= THRESHOLD:
            return self._api(request, "weather", city_parameters(payload, command=False))
        if label == "rate" and probability >= THRESHOLD:
            return self._api(request, "rate", rate_parameters(text, False))
        return self._run(request, "answer", {"text": payload})

    def _api(self, request: Request, name: str, parameters) -> RoutingDecision:
        if isinstance(parameters, str):
            return _local(name, parameters)
        return self._run(request, name, parameters)

    def _run(self, request: Request, operation: str, parameters) -> RoutingDecision:
        route = route_for(operation)
        private = (
            not request.policy.allow_external
            or requires_local(normalize(request.text), request.text)
        )
        reason = _limit(route, self.profiles[operation], request.policy, private)
        if reason:
            return _local(operation, reason)
        intent = Intent(operation, parameters)
        if not valid_parameters(intent.name, intent.parameters, geocode=True):
            raise ValueError("Arguments outside the catalog.")
        code = {"greet": "known_faq", "answer": "explanation"}.get(operation, "current_data")
        return RoutingDecision(
            RoutingAction.EXECUTE, operation, code, route, operation, intent.parameters,
        )
