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

В первоначальной проверке выполнен один запрос генерации. Для него сохранился код `429`, заголовки `Retry-After` и `X-RateLimit-*` тогда не фиксировались. Лимиты OpenRouter и ограничения обслуживающего провайдера могут возвращать одинаковый код `429`. [Лимиты OpenRouter](https://openrouter.ai/docs/api_reference/limits#handling-429-errors) · [Ограничение цены и резервирования](https://openrouter.ai/docs/guides/routing/provider-selection#max-price)

## Диагностика HTTP 429

При повторной проверке 11 декабря 2026 г. публичный каталог ответил `200`. Для каждой проверенной модели цена в каталоге равнялась нулю. Каталог маршрутов подтвердил нулевую цену на опубликованных маршрутах обеих Gemma и Muse Ember. Перед каждым запросом генерации задан нулевой предел цены и отключено переключение провайдеров. `openrouter/free` использован отдельно для диагностики бесплатной генерации.

| Запрос | Результат |
|---|---|
| 1. Повтор Gemma 4 31B (`google/gemma-4-31b-it:free`) | HTTP `429`, 0,691 с. OpenRouter вернул `limit_source: upstream_provider_shared_pool`, провайдер — Google AI Studio. Детали указывают на временное ограничение. Заголовки `Retry-After` и `X-RateLimit-*` отсутствовали. |
| 2. Muse Ember 1.1 (`meta/muse-ember-1.1:free`) | Маршруты Google и Meta опубликованы с нулевой ценой. HTTP `400`, 0,660 с. Причина — в запросе передали `reasoning.enabled: false`, а обслуживший маршрут требует reasoning. Эта попытка установила несовместимость параметра. Генерация Muse Ember остаётся непроверенной. |
| 3. Диагностика через `openrouter/free` | HTTP `429`, 0,739 с. Ответ снова указал Google AI Studio и `upstream_provider_shared_pool`. Заголовки `Retry-After` и `X-RateLimit-*` отсутствовали. |
| 4. Gemma 4 26B A4B (`google/gemma-4-26b-a4b-it:free`) | Эта конкретная бесплатная модель использована для последней проверки. HTTP `429`, 0,945 с. Ответ указал тот же общий пул Google AI Studio. Заголовки `Retry-After` и `X-RateLimit-*` отсутствовали. |

Повтор Gemma подтвердил временное ограничение общего пула провайдера. Первоначальный `429` согласуется с этим результатом. До и после диагностики `GET /api/v1/key` возвращал `200`, остаток бесплатной дневной квоты составлял 50 из 50, расход за сутки — `$0`. По документации OpenRouter при срабатывании собственного лимита бесплатных запросов API передаёт `X-RateLimit-*`, а `Retry-After` может передать интервал ожидания. В полученных ответах интервал повторной попытки не указан. [Происхождение `429`](https://openrouter.ai/docs/api_reference/limits#handling-429-errors) · [Заголовок `Retry-After`](https://openrouter.ai/docs/api_reference/errors-and-debugging#retry-after-header)

Этот раунд из четырёх запросов закончился без содержательного ответа. Muse Ember затем проверена отдельно с настройками reasoning провайдера по умолчанию. Платных запросов не выполнялось.

## Повторная проверка Muse Ember 1.1

11 декабря 2026 г. каталог маршрутов OpenRouter ответил `200` за 0,637 с и подтвердил нулевую цену для опубликованных маршрутов Google и Meta. Из текущего рабочего окружения отправлен один `POST /api/v1/chat/completions` к `meta/muse-ember-1.1:free`. В запросе заданы `max_tokens: 512`, тайм-аут клиента 60 секунд, нулевая предельная цена и отключённое переключение провайдеров. Поле `reasoning` опущено.

- Вопрос: «Почему образуется туман? Ответь одним предложением по-русски.»
- Ответ: «Туман образуется, когда влажный воздух охлаждается до точки росы и водяной пар в нём конденсируется в мельчайшие капли воды у поверхности земли.»
- Результат: HTTP `200` за 2,919 с, маршрут Google, завершение `stop`. OpenRouter учёл 22 входных и 500 выходных токенов и вернул `usage.cost: 0`.

Ответ дан одним предложением на русском и правильно называет охлаждение до точки росы и конденсацию. Модель выбрана основной и указана в локальном `.env`. Проверка подтверждает один диагностический ответ. Качество на контрольном корпусе оценивается по отдельному [протоколу эксперимента](evaluation.md).

## Выбор облачной модели

**Основная модель для пилота — Muse Ember 1.1 через OpenRouter** (`meta/muse-ember-1.1:free`). Выбор подтверждён бесплатным содержательным ответом на русском из текущего рабочего окружения. Фиксированный идентификатор используется для повторных проверок. [Карточка модели](https://openrouter.ai/meta/muse-ember-1.1:free)

| Вариант | Цена, лимиты и доступ |
|---|---|
| **OpenRouter + Muse Ember 1.1 (`:free`)** | `$0` за входные и выходные токены, подтверждён бесплатный ответ. Без пополнения опубликованы лимиты 20 запросов в минуту и 50 в день для бесплатных вариантов. Возможны ограничения обслуживающего провайдера. [Карточка модели](https://openrouter.ai/meta/muse-ember-1.1:free) · [Лимиты](https://openrouter.ai/docs/api_reference/limits) |
| OpenRouter + Gemma 4 31B Instruct (`:free`) | `$0` за входные и выходные токены. При диагностике общий пул провайдера возвращал `429`. [Карточка модели](https://openrouter.ai/google/gemma-4-31b-it:free) |
| Google Gemini API напрямую | Беларусь отсутствует в опубликованном списке стран Google AI Studio и Gemini API. Маршрут через OpenRouter проверяется отдельно с аккаунта студента и из сети демонстрации. [Доступные регионы](https://ai.google.dev/gemini-api/docs/available-regions) |
| Yandex AI Studio + Alice AI LLM Flash | Платный резерв после согласования. При синхронной текстовой генерации рублёвый тариф составляет 0,10 ₽ за 1000 входных и 0,20 ₽ за 1000 выходных токенов с НДС. Yandex Cloud документирует оплату для налоговых резидентов Беларуси. Доступ, квота и условия конкретного аккаунта требуют проверки. [Тарификация](https://yandex.cloud/ru/docs/ai-studio/pricing) · [Оплата](https://yandex.cloud/ru/docs/billing/qa/payment) |

Политики обработки данных зависят в том числе от обслуживающего провайдера. До их проверки используйте только синтетические примеры без переписки, персональных данных и секретов. [Политика обработки данных](https://openrouter.ai/docs/guides/privacy/data-collection)

## Получение ключей и настройка `.env`

1. В Telegram откройте официальный аккаунт [@BotFather](https://t.me/BotFather). Отправьте `/newbot`, задайте отображаемое имя и свободное имя пользователя с окончанием `bot`. Из ответа скопируйте токен в `ASSISTANT_TELEGRAM_BOT_TOKEN`. Для существующего бота откройте `/mybots`, выберите нужного бота и пункт `API Token`. Для проверки `getMe` добавлять бота в группу не требуется. [Руководство Telegram](https://core.telegram.org/bots/tutorial) · [Метод `getMe`](https://core.telegram.org/bots/api#getme)
2. Войдите в OpenRouter из сети будущей демонстрации и откройте [API Keys](https://openrouter.ai/settings/keys). Нажмите `Create Key`, задайте имя, например `coursework-dev`, и скопируйте созданный обычный API-ключ в `ASSISTANT_LLM_API_KEY`. Для пилота достаточно бесплатного доступа без пополнения. Если аккаунт или модель недоступны, зафиксируйте отказ и вернитесь к выбору провайдера. [Начало работы с OpenRouter](https://openrouter.ai/docs/quickstart)
3. В корне проекта создайте `.env` копированием `.env.example`, если локального файла ещё нет. В Bash используйте `test -e .env || cp .env.example .env`. В PowerShell используйте `if (-not (Test-Path .env)) { Copy-Item .env.example .env }`. Откройте именно `.env` в редакторе и заполните поля по образцу ниже. Переменные окружения имеют приоритет над файлом.

```dotenv
ASSISTANT_LOG_LEVEL=INFO
ASSISTANT_REQUEST_TIMEOUT_SECONDS=10
ASSISTANT_TELEGRAM_BOT_TOKEN=
ASSISTANT_LLM_API_KEY=
ASSISTANT_LLM_MODEL=meta/muse-ember-1.1:free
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

После проверки ключа OpenRouter откройте карточку модели и убедитесь, что точный идентификатор заканчивается на `:free` и обе цены равны нулю. Для одного бесплатного пробного запроса используйте `POST /api/v1/chat/completions`. Укажите `model` со значением `meta/muse-ember-1.1:free`, один синтетический запрос в `messages`, `max_tokens` со значением `512` и `provider` со значением `{"allow_fallbacks": false, "max_price": {"prompt": 0, "completion": 0, "request": 0}}`. Поле `reasoning` опустите. Для диагностики используйте тайм-аут клиента 60 секунд. При `429` зафиксируйте остаток дневной квоты и данные ошибки без секретов. Переход на платный вариант требует отдельного согласования. [Справочник запросов OpenRouter](https://openrouter.ai/docs/quickstart)

## Проверка программных клиентов этапа 5

13 декабря 2026 г. из рабочего окружения выполнены отдельные обращения через `build_service` и реальные клиенты HTTPX, после полного офлайн-прогона. Общий срок 10 секунд. Длительность измерена монотонными часами вокруг обработки обращения, HTTP-статус получен из ответа. Задание для модели — «Объясни одним предложением по-русски, почему возникает эхо.»

| Операция и источник | HTTP | Время обработки | Результат и доступный расход |
|---|---:|---:|---|
| `explain`, OpenRouter, `meta/muse-ember-1.1:free` | 429 | 1,297 с | `rate_limited`. Заголовок Retry-After отсутствовал. Токены и фактическая плата неизвестны. |
| `weather`, Open-Meteo | 200 | 1,026 с | `success`. Гродно, −0,7 °C на 13.12.2026 в 11:15 по местному времени. Один вызов, начисления в ответе отсутствуют. |
| `rate`, Frankfurter, источник ECB | 200 | 0,867 с | `success`. За 11.12.2026 опубликован справочный курс 1 EUR = 1,082 USD. Один вызов, начисления в ответе отсутствуют. |
| `explain`, та же модель и задание, один ручной повтор после паузы | 429 | 0,867 с | `rate_limited`. Retry-After снова отсутствовал. Текст генерации, токены и фактическая плата не получены. |

Оба запроса генерации содержали пределы цены 0 USD и отключённое резервирование. Успешный ответ пилота 11 декабря относится к отдельному запросу, выполненному до появления программного клиента. Для воспроизведения через прикладной сервис см. [инструкцию локального запуска](../README.md#как-выполнить-запрос-локально). Форматы сверены с документацией [OpenRouter](https://openrouter.ai/docs/api/reference/overview), [ограничениями цены](https://openrouter.ai/docs/guides/routing/provider-selection#max-price), [Open-Meteo](https://open-meteo.com/en/docs) и [Frankfurter](https://frankfurter.dev/).

### Проба NVIDIA Nemotron 3.5 Lightning

13 декабря 2026 г. каталог OpenRouter подтвердил точный ID `nvidia/nemotron-3.5-lightning:free`. Опубликован один endpoint провайдера Nvidia с тегом `nvidia/nvfp4` и ценами `prompt=0`, `completion=0`. [Каталог endpoints](https://openrouter.ai/api/v1/models/nvidia/nemotron-3.5-lightning:free/endpoints)

Для одного запуска прикладного сервиса модель временно закрепили в процессе проверки. По маршруту `LLM/explain` отправлено одно задание «Объясни в двух предложениях, почему образуется туман». Общий срок составил 10 секунд, `max_tokens=512`, верхняя цена входа, выхода и запроса — 0 USD, резервирование отключено.

| HTTP | Полное время обработки | Завершение и результат адаптера | Фактический расход OpenRouter |
|---:|---:|---|---|
| 200 | 5,769 с | Провайдер `Nvidia`, модель `nvidia/nemotron-3.5-lightning:free`, `finish_reason=length`. Ответ не содержал строкового текста в `message.content`. Адаптер вернул `invalid_response`. | 146 входных и 512 выходных токенов, `usage.cost=0` USD. |

Лимит выходных токенов исчерпан. Подтверждены вызов выбранной модели и фактическая нулевая плата. Живая проверка содержательного ответа через адаптер OpenRouter остаётся открытой.

### Прямая проверка Gemini API

13 декабря 2026 г. в локальном `.env` обнаружен непустой `GEMINI_API_KEY`. Для стандартной текстовой генерации `gemini-3.5-flash-lite` Google публикует бесплатные входные и выходные токены на Free Tier. Тариф конкретного проекта проверяется в столбце **Billing Tier** на странице Projects в Google AI Studio. [Цена модели](https://ai.google.dev/gemini-api/docs/pricing#gemini-3.5-flash-lite) · [Проверка тарифа проекта](https://ai.google.dev/gemini-api/docs/billing#verify-billing)

Перед вызовом владелец подтвердил активный Free Tier для проекта нового ключа. В обоих случаях использовались официальный OpenAI-совместимый endpoint Google, модель `gemini-3.5-flash-lite`, общий срок 10 секунд и синтетическое задание «Объясни в двух предложениях, почему образуется туман». Каждый запуск выполнил один POST. [Документация Google](https://ai.google.dev/gemini-api/docs/openai)

| Проверка | HTTP | Время | Результат | Входные / выходные токены |
|---|---:|---:|---|---:|
| Прямой диагностический запрос | 200 | 1,760 с | Два предложения на русском, `finish_reason=stop`. Ответ объясняет охлаждение до точки росы и конденсацию водяного пара в капли. | 15 / 68 |
| `AssistantService.process → LLM/explain → Gemini` | 200 | 1,451 с | `success`, один внешний вызов, `finish_reason=stop`. Два предложения на русском описывают охлаждение у поверхности и образование взвешенных капель. | 111 / 75 |

Ответ через сервис: «Туман образуется, когда теплый и влажный воздух соприкасается с более холодной поверхностью земли или воды, в результате чего содержащийся в нем водяной пар охлаждается и конденсируется. Это приводит к появлению взвешенных в воздухе мельчайших капель воды, которые и создают видимую пелену.»

В первой строке измерен прямой запрос, во второй — полное время прикладной обработки, включая маршрутизацию и вызов модели с системной инструкцией. Поставщик сообщил статистику токенов. Поле фактического денежного начисления в обоих ответах отсутствовало.
