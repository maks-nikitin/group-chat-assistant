from chat_assistant.clients.http import JsonClient, ServiceError
from chat_assistant.contracts import ProcessingStatus


class MyMemory:
    source = "MyMemory"

    def __init__(self, http: JsonClient) -> None:
        self.http = http

    async def translate(self, text: str, target: str, seconds: float) -> str:
        # The service needs a source language. Cyrillic is read as Russian.
        origin = "ru" if any("а" <= c <= "я" for c in text.casefold()) else "en"
        if origin == target:
            origin = "en" if target == "ru" else "ru"

        def parse(data: dict) -> str:
            if int(data["responseStatus"]) != 200:
                raise ServiceError(ProcessingStatus.UNAVAILABLE)
            result = data["responseData"]["translatedText"]
            if not isinstance(result, str) or not result.strip():
                raise ValueError("Empty translation.")
            return result

        return await self.http.fetch(
            "GET", "https://api.mymemory.translated.net/get", parse, seconds,
            params={"q": text, "langpair": f"{origin}|{target}"},
        )
