# Протокол тестирования

Документ фиксирует приёмочные сценарии итоговой работы. Команды выполняются из корня
репозитория после `python -m pip install -e ".[dev]"`.

## Автоматические проверки

```bash
ruff check .
ruff format --check .
pytest
python -m compileall -q src
```

Фактический результат локального прогона 11 августа 2026 года на Python 3.9.6:

- `ruff check .` — `All checks passed!`;
- `ruff format --check .` — 22 файла отформатированы;
- `pytest` — 18 тестов пройдено за 0,12 с;
- покрытие — 85,16% при установленном пороге 85%;
- `compileall` — исходники компилируются без ошибок.

## Приёмочные сценарии

Все четыре сценария можно запустить одной командой:

```bash
python scripts/demo.py
```

### 1. Валидный запрос

- Условие: mock-провайдер, текст длиннее 30 символов.
- Ожидание: `HTTP 200`, `degraded=false`, `cached=false`, заполнены summary/provider/model.
- Автотест: `test_successful_summary_is_cleaned_and_correlated`.

### 2. Ошибка ввода

- Условие: текст `коротко`.
- Ожидание: `HTTP 422`, клиент получает точное описание ограничения.
- Автотест: `test_invalid_input_returns_422`.

### 3. Недоступность модели

- Условие: OpenAI-адаптер без `APP_LLM_API_KEY` или тестовый клиент с принудительной
  сетевой ошибкой.
- Ожидание: `HTTP 200`, `X-Degraded-Mode: true`, `degraded=true`, локальный extractive
  summary, событие `llm_fallback_activated` в логах.
- Автотест: `test_provider_failure_returns_local_fallback`.

### 4. Повторный запрос

- Условие: два одинаковых валидных запроса в пределах TTL.
- Ожидание: второй ответ содержит `cached=true`, LLM-клиент вызван один раз, в логах есть
  `cache_hit`.
- Автотест: `test_repeated_request_uses_cache`.

Фактический demo-прогон подтвердил все четыре HTTP-статуса и признаки ответа. В одном
локальном измерении первый mock-запрос занял 0,385 мс, повторный cache hit — 0,064 мс;
значения зависят от среды и приведены только как подтверждение работы кеша.

## Ручная HTTP-проверка

```bash
uvicorn llm_summary_service.main:app
```

В другом терминале:

```bash
curl -i http://127.0.0.1:8000/health

curl -i -X POST http://127.0.0.1:8000/v1/summarize \
  -H 'Content-Type: application/json' \
  -d '{"text":"Первое достаточно длинное предложение. Второе важное предложение. Третье дополнительное предложение.","max_sentences":2,"language":"ru"}'
```

Ручная проверка дополняет автоматические тесты и позволяет увидеть JSON-логи, заголовки
`X-Request-ID` и `X-Degraded-Mode` в реальном HTTP-ответе.
