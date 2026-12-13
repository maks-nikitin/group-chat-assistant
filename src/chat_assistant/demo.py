"""Run a single synthetic request from the terminal."""

import argparse
import asyncio

import httpx
from pydantic import ValidationError

from chat_assistant.contracts import Request, RequestPolicy
from chat_assistant.service import build_service
from chat_assistant.settings import Settings


async def run(text: str, external: bool) -> None:
    settings = Settings()
    async with httpx.AsyncClient() as client:
        service = build_service(settings, client, hybrid=True)
        request = Request(text, policy=RequestPolicy(allow_external=external))
        outcome = await service.process(request)
    decision = outcome.decision
    print(decision.action, decision.route or "—", decision.operation or "—", decision.reason_code)
    print(outcome.text)
    if outcome.result:
        print(outcome.result.status, outcome.result.usage)
    print(f"{outcome.elapsed_seconds:.3f} с")


def main() -> None:
    parser = argparse.ArgumentParser(description="Проверка одного обращения к ассистенту.")
    parser.add_argument("text", help="Текст текущего задания")
    parser.add_argument("--allow-external", action="store_true", help="Разрешить внешний запрос")
    args = parser.parse_args()
    try:
        asyncio.run(run(args.text, args.allow_external))
    except (ValidationError, OSError, UnicodeError):
        parser.exit(1, "Проверьте настройки ASSISTANT_* и локальный .env.\n")


if __name__ == "__main__":
    main()
