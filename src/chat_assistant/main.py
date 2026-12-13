import argparse
import asyncio
import logging
import sqlite3

from pydantic import ValidationError

from chat_assistant.settings import Settings

logger = logging.getLogger(__name__)


def main() -> int:
    parser = argparse.ArgumentParser(description="Групповой ассистент Telegram.")
    parser.add_argument("--telegram", action="store_true", help="Запустить long polling")
    parser.add_argument("--allow-external", action="store_true",
                        help="Разрешить внешнюю обработку адресованных запросов")
    parser.add_argument("--rules-only", action="store_true",
                        help="Базовый маршрутизатор без классификатора")
    args = parser.parse_args()
    try:
        settings = Settings()
    except (ValidationError, OSError, UnicodeError):
        logging.basicConfig(
            level=logging.ERROR, format="%(levelname)s %(message)s"
        )
        logger.error("Invalid configuration. Check ASSISTANT_* and .env.")
        return 1

    logging.basicConfig(
        level=settings.log_level,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    if args.telegram:
        from aiogram.exceptions import TelegramAPIError
        from aiogram.utils.token import TokenValidationError

        from chat_assistant.telegram_adapter import run_polling

        # Library diagnostics may include update bodies, URLs or HTTP headers.
        logging.captureWarnings(True)
        for handler in logging.getLogger().handlers:
            handler.addFilter(_safe_polling_log)
        try:
            asyncio.run(run_polling(
                settings, allow_external=args.allow_external, hybrid=not args.rules_only,
            ))
        except (OSError, sqlite3.Error, TelegramAPIError, TokenValidationError, ValueError) as error:
            logger.error("Telegram startup failed (%s). Check token, network, webhook and SQLite path.",
                         type(error).__name__)
            return 1
        except KeyboardInterrupt:
            pass
    else:
        logger.info("Local startup check passed.")
    return 0


def _safe_polling_log(record: logging.LogRecord) -> bool:
    if record.name.startswith("chat_assistant.") or record.name == __name__:
        return True
    if record.levelno < logging.WARNING:
        return False
    record.msg = "Polling dependency reported a warning or error."
    record.args = ()
    record.exc_info = record.exc_text = record.stack_info = None
    return True


if __name__ == "__main__":
    raise SystemExit(main())
