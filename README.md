# LLM Summary Service

Production-like HTTP-сервис для краткого изложения текста. Сервис умеет работать с
OpenAI-совместимым API, но по умолчанию запускается с детерминированным mock-провайдером:
для первого старта API-ключ и доступ в интернет не нужны.

## Возможности

- `POST /v1/summarize` с валидацией текста, языка и размера ответа;
- OpenAI-совместимый LLM-клиент с таймаутом, ретраями и обработкой HTTP/сетевых ошибок;
- локальный extractive fallback при отсутствии ключа или недоступности провайдера;
- in-memory TTL/LRU-кеш повторных запросов;
- структурированные JSON-логи без содержимого исходного текста и секретов;
- корреляция по `X-Request-ID`, явный `X-Degraded-Mode` для fallback-ответов;
- health check, OpenAPI/Swagger, тесты, Docker и GitHub Actions.

## Архитектура

```mermaid
flowchart LR
    Client["HTTP-клиент"] --> API["FastAPI / валидация"]
    API --> Service["SummarizationService"]
    Service --> Cache{"TTL/LRU-кеш"}
    Cache -->|hit| Post["Формирование ответа"]
    Cache -->|miss| LLM["LLM adapter"]
    LLM -->|успех| Clean["Пост-обработка"]
    LLM -->|ошибка| Fallback["Локальный fallback"]
    Clean --> Cache
    Clean --> Post
    Fallback --> Post
```

Слои проекта:

| Слой | Ответственность |
|---|---|
| `api/routes.py` | HTTP-контракт и заголовки ответа |
| `services/summarizer.py` | сценарий, prompt, cache flow, fallback, пост-обработка |
| `llm/client.py` | mock и OpenAI-совместимый HTTP-клиенты |
| `cache.py` | конкурентно-безопасный TTL/LRU-кеш |
| `config.py` | типизированные настройки из окружения |
| `logging_config.py` | JSON-логирование |

## Быстрый старт

Нужен Python 3.9+.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[dev]"
cp .env.example .env
uvicorn llm_summary_service.main:app --reload
```

Сервис доступен на `http://127.0.0.1:8000`, интерактивная документация — на
`http://127.0.0.1:8000/docs`.

Запуск одной командой через Docker:

```bash
docker compose up --build
```

## API

### Проверка состояния

```bash
curl -s http://127.0.0.1:8000/health
```

```json
{
  "status": "ok",
  "environment": "dev",
  "llm_provider": "mock",
  "cache_enabled": true
}
```

### Суммаризация

```bash
curl -s -X POST http://127.0.0.1:8000/v1/summarize \
  -H 'Content-Type: application/json' \
  -H 'X-Request-ID: demo-001' \
  -d '{
    "text": "Большие языковые модели помогают обрабатывать естественный язык. Production-сервис должен контролировать ошибки, таймауты и секреты. Кеш уменьшает задержку повторных запросов.",
    "max_sentences": 2,
    "language": "ru"
  }'
```

```json
{
  "request_id": "demo-001",
  "summary": "Большие языковые модели помогают обрабатывать естественный язык. Production-сервис должен контролировать ошибки, таймауты и секреты.",
  "provider": "mock",
  "model": "mock-deterministic-v1",
  "degraded": false,
  "fallback_reason": null,
  "cached": false,
  "processing_ms": 0.12
}
```

Повторный идентичный запрос вернёт `"cached": true`. Ключ кеша учитывает текст,
ограничение предложений, язык, провайдера и модель. В содержимое логов попадает только
первые 12 символов SHA-256 ключа, а не пользовательский текст.

### Ошибка валидации

```bash
curl -i -X POST http://127.0.0.1:8000/v1/summarize \
  -H 'Content-Type: application/json' \
  -d '{"text":"коротко"}'
```

Ответ: `HTTP 422` со стандартным описанием ошибки FastAPI/Pydantic.

### Проверка fallback

Запустите второй экземпляр без API-ключа с реальным адаптером:

```bash
APP_LLM_PROVIDER=openai APP_LLM_API_KEY= \
  uvicorn llm_summary_service.main:app --port 8001
```

Валидный запрос к порту `8001` вернёт `HTTP 200`, заголовок
`X-Degraded-Mode: true`, `"provider": "local-fallback"` и
`"degraded": true`. Fallback не кешируется: после восстановления провайдера следующий
запрос снова попробует вызвать LLM.

## Конфигурация

Настройки загружаются из переменных `APP_*` и локального `.env`.

| Переменная | По умолчанию | Назначение |
|---|---:|---|
| `APP_ENV` | `dev` | окружение: `dev`, `test`, `prod` |
| `APP_LOG_LEVEL` | `INFO` | уровень логов |
| `APP_LLM_PROVIDER` | `mock` | `mock` или `openai` |
| `APP_LLM_API_KEY` | пусто | секрет провайдера |
| `APP_LLM_BASE_URL` | `https://api.openai.com/v1` | OpenAI-совместимый endpoint |
| `APP_LLM_MODEL` | `gpt-4o-mini` | имя модели |
| `APP_LLM_TIMEOUT_SECONDS` | `10` | общий timeout HTTP-запроса |
| `APP_LLM_MAX_RETRIES` | `2` | число повторов после retryable-сбоя |
| `APP_CACHE_TTL_SECONDS` | `300` | TTL записи кеша |
| `APP_CACHE_MAX_ENTRIES` | `512` | верхняя граница числа записей |

Для любого OpenAI-совместимого провайдера задайте `APP_LLM_BASE_URL`,
`APP_LLM_MODEL` и `APP_LLM_API_KEY`. Ключ храните только в `.env` или secret store CI/CD.

## Обработка ошибок

| Сценарий | Поведение |
|---|---|
| Некорректный JSON/параметры | `HTTP 422` |
| Timeout, сеть, HTTP 429/5xx | ретраи с exponential backoff, затем fallback |
| HTTP 4xx провайдера | немедленный fallback |
| Пустой/неожиданный ответ модели | fallback |
| Необработанная внутренняя ошибка | `HTTP 500`, безопасное сообщение и request ID |

Fallback сохраняет доступность API, но ответ явно помечается как degraded. Причина не
содержит API-ключ, response body провайдера или пользовательский текст.

## Логи и наблюдаемость

Каждая строка — JSON. Ключевые события:

- `request_accepted`;
- `cache_hit` / `cache_miss`;
- `prompt_built` (только длина, без prompt-текста);
- `llm_response_received` (только метаданные);
- `llm_http_error` / `llm_network_error`;
- `llm_fallback_activated`.

Клиент может передать `X-Request-ID`; иначе сервис создаст UUID. Значение возвращается в
заголовке и теле ответа.

## Тесты и контроль качества

```bash
make check
python scripts/demo.py
```

Тестовый набор подтверждает:

- валидный запрос и очистку LLM-ответа;
- `HTTP 422` на ошибке ввода;
- fallback при имитации сетевого сбоя;
- cache hit и отсутствие повторного LLM-вызова;
- TTL, LRU-eviction и очистку кеша;
- безопасный health endpoint и конфигурацию.

Подробный протокол находится в [TESTING.md](TESTING.md).

### Демонстрация обязательных сценариев

Команда `python scripts/demo.py` воспроизводит четыре сценария из задания без
API-ключа и сетевых запросов: успешный ответ, cache hit, ошибку валидации и fallback.
Ниже зафиксирован результат контрольного запуска 14 сентября 2026 года.

![Результаты демонстрации сервиса](docs/demo-results.png)

CI запускается для каждого Pull Request и push в `main` на Python 3.9 и 3.12:
установка пакета, Ruff, проверка форматирования, Pytest с coverage ≥ 85% и `compileall`.

## Безопасность и ограничения

- `.env` находится в `.gitignore`, в репозитории есть только `.env.example` без ключа;
- секрет не логируется и не возвращается API;
- сервис отправляет пользовательский текст на URL из `APP_LLM_BASE_URL` только при
  `APP_LLM_PROVIDER=openai`;
- in-memory кеш локален процессу и сбрасывается при рестарте; для нескольких реплик нужен
  внешний кеш (например, Redis);
- mock-провайдер нужен для разработки и демонстрации, а не для смысловой суммаризации;
- перед production-развёртыванием следует добавить аутентификацию, rate limiting,
  метрики и централизованный secret store.

## Структура репозитория

```text
.
├── .github/workflows/ci.yml
├── scripts/demo.py
├── src/llm_summary_service/
│   ├── api/routes.py
│   ├── llm/client.py
│   ├── services/summarizer.py
│   ├── cache.py
│   ├── config.py
│   ├── logging_config.py
│   ├── main.py
│   └── schemas.py
├── tests/
├── .env.example
├── Dockerfile
├── docker-compose.yml
├── Makefile
├── PR_DESCRIPTION.md
└── pyproject.toml
```
