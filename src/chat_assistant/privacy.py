"""Local signals used before a request can be sent to an external handler."""

import re

# Also remove these directives from the classification copy. A prohibition
# such as "не передавай данные в облако" is not a second task or a privacy FAQ.
_LOCAL_ONLY = re.compile(
    r"\b(?:(?:только )?(?:локально|офлайн|на устройстве|внутри чата)\b|"
    r"без (?:внешн\w* (?:сервис\w*|вызов\w*|запрос\w*)|облака|интернета|сети)|"
    r"без (?:передачи|отправки|обращения|доступа|подключения)\b|"
    r"(?:запрещаю|нельзя|не разрешаю) (?:передавать|отправлять|использовать)|"
    r"не (?:передавай(?:те)?|передавать|отправляй(?:те)?|отправлять|"
    r"посылай|высылай)|не (?:используй(?:те)?|использовать|обращайся) "
    r"(?=(?:к |во? )?(?:внешн|сет|интернет|облак|llm)))"
    r"(?: (?:мой |мои |этот )?(?:текст|данные|задание|сообщение))?"
    r"(?: (?:к |во? |на )?(?:наружу|сеть|интернет|облак\w*|llm|"
    r"внешн\w* сервис\w*))?"
)
_SECRET = re.compile(
    r"\b(?:[a-z][a-z0-9_]*_)?(?:пароль|password|passwd|api[ _-]?key|"
    r"api[ -]?ключ|ключ\s+api|токен|token|secret)"
    r"\s*[:=]\s*\S+|\bbearer\s+[a-z0-9._~+/=-]+|"
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----|\bsk-[a-z0-9_-]{12,}|"
    r"\b\d{6,12}:[a-z0-9_-]{20,}", re.IGNORECASE,
)


# Explicit Telegram identifiers pasted into a task are also delivery metadata.
_CHAT_IDENTIFIER = re.compile(
    r"\b(?:chat|user|sender|group|participant|message_thread)[ _-]?id\s*[:=]\s*-?\d+"
    r"|(?<!\w)-100\d{8,}\b|(?<![\w/])@[a-z][a-z0-9_]{3,}\b", re.IGNORECASE,
)


def without_privacy_directives(normalized: str) -> str:
    return " ".join(_LOCAL_ONLY.sub(" ", normalized).split())


def requires_local(normalized: str, original: str) -> bool:
    return bool(
        _LOCAL_ONLY.search(normalized) or _SECRET.search(original)
        or _CHAT_IDENTIFIER.search(original)
    )
