import logging

from pydantic import ValidationError

from chat_assistant.settings import Settings

logger = logging.getLogger(__name__)


def main() -> int:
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
    logger.info("Local startup check passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
