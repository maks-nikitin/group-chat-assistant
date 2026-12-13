from collections.abc import Mapping

from chat_assistant.catalog import valid_parameters
from chat_assistant.clients.llm import LLMProvider
from chat_assistant.contracts import ParameterValue, ProcessingResult, ProcessingStatus, Usage
from chat_assistant.intents import normalize
from chat_assistant.privacy import requires_local

_SYSTEM = (
    "Ты ассистент группового чата. Отвечай по-русски, если пользователь не просит "
    "другой язык. У тебя есть только текущее задание. Не выдумывай актуальную "
    "погоду, курсы валют или настройки бота. Для вопросов о валютной паре и дате "
    "публикации объясняй только общие принципы. Если для ответа нужны текущие "
    "данные или конфигурация, сообщи об этом."
)
_TASK = {
    "explain": "Дай понятное объяснение.",
    "generate": "Составь запрошенный текст.",
    "answer": (
        "Ответь кратко и по делу. Не выдумывай сведения о группе, расписании и сроках: "
        "если их нет в сообщении, так и скажи. Ты не можешь выполнять действия: ставить "
        "напоминания, покупать, отправлять. О такой просьбе скажи это прямо."
    ),
}


class LLMHandler:
    def __init__(self, provider: LLMProvider) -> None:
        self.provider = provider

    async def handle(
        self, operation: str, parameters: Mapping[str, ParameterValue], *,
        remaining_seconds: float,
    ) -> ProcessingResult:
        local = Usage(external_calls=0)
        if remaining_seconds <= 0:
            return ProcessingResult(
                ProcessingStatus.TIMEOUT, "Время запроса истекло.", usage=local,
            )
        if operation not in _TASK or not valid_parameters(operation, parameters):
            return ProcessingResult(
                ProcessingStatus.INVALID_RESPONSE, "Некорректное задание для модели.", usage=local,
            )
        text = str(parameters["text"])
        if requires_local(normalize(text), text):
            return ProcessingResult(
                ProcessingStatus.ACCESS_DENIED, "Передача задания модели запрещена.", usage=local,
            )
        instruction = f"{_SYSTEM} {_TASK[operation]}"
        return await self.provider.generate(instruction, text, remaining_seconds)
