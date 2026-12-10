# Доступ к внешним сервисам

Результаты получены 11 декабря 2026 г. из текущего рабочего окружения. Доступ из сети, где будет проходить защита, проверяется отдельно. В первой таблице приведено полное время отдельных HTTP-запросов по `curl`, включая установление соединения. Эти значения относятся к проверке доступности.

| Сервис | Запрос | Наблюдение |
|---|---|---|
| Telegram Bot API | `GET /bot0:invalid/getMe` | HTTP `401`, `ok: false`, `Unauthorized: invalid token specified`, 0,843 с. API отвечает. Для подтверждения доступа к боту нужен его токен. |
| Open-Meteo | `GET /v1/forecast` с координатами Гродно, `current=temperature_2m`, `timezone=Europe/Minsk` | HTTP `200`, 1,011 с. Модельная температура `1,0 °C` на `2026-12-11T01:00` по Минску. |
| Frankfurter | `GET /v2/providers/ecb/rate/eur/usd` | HTTP `200`, 0,813 с. ECB опубликовал `1 EUR = 1,0855 USD` на `2026-12-10`. |
| OpenRouter | `GET /api/v1/models` и `GET /api/v1/models/google/gemma-4-31b-it:free/endpoints` | Оба запроса вернули HTTP `200`. В каталоге есть выбранная модель с нулевой ценой входа и выхода. Найден один опубликованный маршрут обслуживания через Google AI Studio. Доступ аккаунта и генерация требуют отдельной проверки. |

При первом запуске в песочнице DNS-запросы завершились ошибкой. Результаты первой таблицы получены при повторной проверке с разрешённым сетевым доступом.

## Проверка с ключами

| Запрос | Результат 11 декабря 2026 г. |
|---|---|
| Telegram `GET …/getMe` | HTTP `200`, 3,841 с. `ok: true`, `is_bot: true`. Токен действителен. |
| OpenRouter `GET /api/v1/key` | HTTP `200`, 0,920 с. Ключ действителен. Ответ подтвердил бесплатный аккаунт и суточную квоту `50`, из них использовано `0`, доступно `50`. Поля денежного лимита ключа и его остатка вернули `null`, расход за текущие сутки — `0`. |
| OpenRouter, каталог маршрутов конкретной модели | HTTP `200`, 0,691 с. Для опубликованных маршрутов подтверждена нулевая цена входных и выходных токенов. |
| OpenRouter `POST /api/v1/chat/completions` | HTTP `429`, 0,747 с. Отправлен один запрос к `google/gemma-4-31b-it:free` с синтетической фразой о тумане, лимитом ответа 128 токенов, нулевой предельной ценой и отключённым резервированием провайдеров. Текст и данные об использовании токенов не получены. Содержательность ответа на русском остаётся непроверенной. |
| OpenRouter `GET /api/v1/key` после запроса | HTTP `200`. Расход за сутки остался `0`, доступно `50` из `50` запросов. Причина `429` по этим счётчикам не установлена. |

Платных запросов, автоматического переключения модели и повторной генерации не было. Для завершения этапа нужен успешный бесплатный ответ этой модели из сети демонстрации. Лимиты OpenRouter и ограничения обслуживающего провайдера могут возвращать одинаковый код `429`. [Лимиты OpenRouter](https://openrouter.ai/docs/api_reference/limits#handling-429-errors) · [Ограничение цены и резервирования](https://openrouter.ai/docs/guides/routing/provider-selection#max-price)

## Выбор облачной модели

**Для бесплатного пилота выбран OpenRouter с Gemma 4 31B Instruct** (`google/gemma-4-31b-it:free`). У модели опубликована поддержка нескольких языков. Фиксированный идентификатор позволяет проверять ответы одной модели на русскоязычных сценариях. Авторизация аккаунта подтверждена. Успешная генерация и качество ответа остаются непроверенными после `429`. [Карточка модели](https://openrouter.ai/google/gemma-4-31b-it:free)

| Вариант | Цена, лимиты и доступ |
|---|---|
| **OpenRouter + Gemma 4 31B Instruct (`:free`)** | `$0` за входные и выходные токены. Без пополнения опубликованы лимиты 20 запросов в минуту и 50 в день для бесплатных вариантов. Возможны ограничения обслуживающего провайдера. Контекст в каталоге — 262 144 токена, максимум ответа у найденного маршрута — 32 768. Дневной лимит позволяет провести короткий пилот. Контрольный прогон с повторами следует разбить по дням с учётом числа LLM-вызовов. [Каталог](https://openrouter.ai/collections/free-models/) · [Лимиты](https://openrouter.ai/docs/api_reference/limits) |
| Google Gemini API напрямую | Беларусь отсутствует в опубликованном списке стран Google AI Studio и Gemini API. Маршрут через OpenRouter проверяется отдельно с аккаунта студента и из сети демонстрации. [Доступные регионы](https://ai.google.dev/gemini-api/docs/available-regions) |
| Yandex AI Studio + Alice AI LLM Flash | Платный резерв после согласования. При синхронной текстовой генерации рублёвый тариф составляет 0,10 ₽ за 1000 входных и 0,20 ₽ за 1000 выходных токенов с НДС. Yandex Cloud документирует оплату для налоговых резидентов Беларуси. Доступ, квота и условия конкретного аккаунта требуют проверки. [Тарификация](https://yandex.cloud/ru/docs/ai-studio/pricing) · [Оплата](https://yandex.cloud/ru/docs/billing/qa/payment) |

Параметры одного пробного LLM-запроса: синтетическая русскоязычная фраза, один ход, до 128 выходных токенов, бюджет генерации `$0`. Для пилота достаточно короткого запроса «Почему образуется туман? Ответь одним предложением». Зафиксируйте модель, HTTP-статус, наличие содержательного ответа и расход в кабинете. Политики обработки данных зависят в том числе от обслуживающего провайдера. До их проверки используйте только синтетические примеры без переписки, персональных данных и секретов. [Политика обработки данных](https://openrouter.ai/docs/guides/privacy/data-collection)

## Получение ключей и настройка `.env`

1. В Telegram откройте официальный аккаунт [@BotFather](https://t.me/BotFather). Отправьте `/newbot`, задайте отображаемое имя и свободное имя пользователя с окончанием `bot`. Из ответа скопируйте токен в `ASSISTANT_TELEGRAM_BOT_TOKEN`. Для существующего бота откройте `/mybots`, выберите нужного бота и пункт `API Token`. Для проверки `getMe` добавлять бота в группу не требуется. [Руководство Telegram](https://core.telegram.org/bots/tutorial) · [Метод `getMe`](https://core.telegram.org/bots/api#getme)
2. Войдите в OpenRouter из сети будущей демонстрации и откройте [API Keys](https://openrouter.ai/settings/keys). Нажмите `Create Key`, задайте имя, например `coursework-dev`, и скопируйте созданный обычный API-ключ в `ASSISTANT_LLM_API_KEY`. Для пилота достаточно бесплатного доступа без пополнения. Если аккаунт или модель недоступны, зафиксируйте отказ и вернитесь к выбору провайдера. [Начало работы с OpenRouter](https://openrouter.ai/docs/quickstart)
3. В корне проекта создайте `.env` копированием `.env.example`, если локального файла ещё нет. В Bash используйте `test -e .env || cp .env.example .env`. В PowerShell используйте `if (-not (Test-Path .env)) { Copy-Item .env.example .env }`. Откройте именно `.env` в редакторе и заполните поля по образцу ниже. Переменные окружения имеют приоритет над файлом.

```dotenv
ASSISTANT_LOG_LEVEL=INFO
ASSISTANT_REQUEST_TIMEOUT_SECONDS=10
ASSISTANT_TELEGRAM_BOT_TOKEN=
ASSISTANT_LLM_API_KEY=
ASSISTANT_LLM_MODEL=google/gemma-4-31b-it:free
ASSISTANT_LLM_BASE_URL=https://openrouter.ai/api/v1
```

Храните оба секрета только локально. Перед любым добавлением файлов в Git можно проверить `git check-ignore -v .env`. Для Open-Meteo в учебном некоммерческом режиме и публичного API Frankfurter ключи не нужны. Open-Meteo публикует пределы бесплатного доступа: 600 запросов в минуту, 5 000 в час, 10 000 в день и 300 000 в месяц. Возвращаемую температуру сопровождайте временем, единицей и атрибуцией источника. Для курсов сохраняйте направление пары, дату и источник ECB. [Тарифы Open-Meteo](https://open-meteo.com/en/pricing) · [Документация Frankfurter](https://frankfurter.dev/)

## Повторение проверок

Следующие команды используют открытые API без ключей. В PowerShell вызывайте `curl.exe`.

```bash
curl -sS --max-time 15 -w '\nHTTP %{http_code}; %{time_total}s\n' 'https://api.telegram.org/bot0:invalid/getMe'
curl -sS --max-time 15 -w '\nHTTP %{http_code}; %{time_total}s\n' 'https://api.open-meteo.com/v1/forecast?latitude=53.6694&longitude=23.8131&current=temperature_2m&timezone=Europe%2FMinsk'
curl -sS --max-time 15 -w '\nHTTP %{http_code}; %{time_total}s\n' 'https://api.frankfurter.dev/v2/providers/ecb/rate/eur/usd'
```

Для проверки ключей сохраните следующий блок во временный файл `check_access.py` вне проекта. Запустите из корня проекта команду `.venv/bin/python <путь-к-файлу> telegram` или `.venv/bin/python <путь-к-файлу> openrouter`, подставив путь к файлу. В Windows используйте `.\.venv\Scripts\python.exe`. Блок выводит результат авторизации без токенов и тел ответов с ошибками. Запрос OpenRouter читает метаданные ключа и расход без генерации. [Проверка ключа OpenRouter](https://openrouter.ai/docs/api_reference/limits#checking-your-limits)

```python
import json
import sys
from contextlib import closing
from http.client import HTTPSConnection, HTTPException

from chat_assistant.settings import Settings

if len(sys.argv) != 2 or sys.argv[1] not in {"telegram", "openrouter"}:
    raise SystemExit("Choose telegram or openrouter.")

try:
    settings = Settings()
except (ValueError, OSError):
    raise SystemExit("Invalid configuration.") from None

service = sys.argv[1]
headers = {}
if service == "telegram":
    if settings.telegram_bot_token is None:
        raise SystemExit("ASSISTANT_TELEGRAM_BOT_TOKEN is missing.")
    host = "api.telegram.org"
    path = f"/bot{settings.telegram_bot_token.get_secret_value()}/getMe"
else:
    if settings.llm_api_key is None:
        raise SystemExit("ASSISTANT_LLM_API_KEY is missing.")
    host = "openrouter.ai"
    path = "/api/v1/key"
    headers["Authorization"] = f"Bearer {settings.llm_api_key.get_secret_value()}"

try:
    with closing(HTTPSConnection(host, timeout=15)) as connection:
        connection.request("GET", path, headers=headers)
        response = connection.getresponse()
        print(f"{service}: HTTP {response.status}")
        if response.status != 200:
            raise SystemExit(1)
        data = json.load(response)
except (OSError, HTTPException, ValueError):
    raise SystemExit(f"{service}: request or response failed.") from None

if service == "telegram":
    if data.get("ok") is not True or not data.get("result", {}).get("is_bot"):
        raise SystemExit("Bot identity could not be confirmed.")
    print("Bot identity confirmed.")
else:
    key_info = data.get("data")
    if not isinstance(key_info, dict):
        raise SystemExit("Key metadata is missing.")
    print({name: key_info.get(name) for name in (
        "is_free_tier", "usage_daily", "free_model_daily_requests",
    )})
```

После проверки ключа OpenRouter откройте карточку модели и убедитесь, что точный идентификатор заканчивается на `:free` и обе цены равны нулю. Для одного бесплатного пробного запроса используйте `POST /api/v1/chat/completions`. Укажите `model` со значением `google/gemma-4-31b-it:free`, один синтетический запрос в `messages`, `max_tokens` со значением `128` и `provider` со значением `{"allow_fallbacks": false, "max_price": {"prompt": 0, "completion": 0, "request": 0}}`. При `429` зафиксируйте остаток дневной квоты и данные ошибки без секретов. Переход на платный вариант требует отдельного согласования. [Справочник запросов OpenRouter](https://openrouter.ai/docs/quickstart)
