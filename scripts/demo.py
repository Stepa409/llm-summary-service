"""Run the acceptance scenarios without opening a network port."""

import json

from fastapi.testclient import TestClient

from llm_summary_service.config import Settings
from llm_summary_service.main import create_app

TEXT = (
    "Большие языковые модели помогают обрабатывать естественный язык. "
    "Production-сервис должен контролировать ошибки, таймауты и секреты. "
    "Кеш уменьшает задержку повторных запросов."
)


def print_case(name: str, status: int, payload) -> None:
    print("\n" + name + " — HTTP " + str(status))
    print(json.dumps(payload, ensure_ascii=False, indent=2))


def main() -> None:
    success_client = TestClient(create_app(Settings(_env_file=None)))
    request = {"text": TEXT, "max_sentences": 2, "language": "ru"}

    success = success_client.post("/v1/summarize", json=request)
    print_case("Успешный запрос", success.status_code, success.json())

    cached = success_client.post("/v1/summarize", json=request)
    print_case("Повторный запрос (cache hit)", cached.status_code, cached.json())

    invalid = success_client.post("/v1/summarize", json={"text": "коротко"})
    print_case("Ошибка валидации", invalid.status_code, invalid.json())

    fallback_settings = Settings(llm_provider="openai", llm_api_key="", _env_file=None)
    fallback_client = TestClient(create_app(fallback_settings))
    fallback = fallback_client.post("/v1/summarize", json=request)
    print_case("Fallback без API-ключа", fallback.status_code, fallback.json())


if __name__ == "__main__":
    main()
