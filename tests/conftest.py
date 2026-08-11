from typing import Optional

import pytest
from fastapi.testclient import TestClient

from llm_summary_service.config import Settings
from llm_summary_service.llm import LLMResult, LLMUnavailableError
from llm_summary_service.main import create_app


class StubLLMClient:
    def __init__(self, text: str = "Summary: Проверенное краткое содержание.") -> None:
        self.text = text
        self.calls = 0

    async def generate(self, system_prompt: str, user_prompt: str) -> LLMResult:
        self.calls += 1
        assert "Do not invent information" in system_prompt
        assert "Текст:" in user_prompt
        return LLMResult(text=self.text, provider="stub", model="stub-v1")


class FailingLLMClient:
    def __init__(self, reason: str = "simulated network outage") -> None:
        self.reason = reason
        self.calls = 0

    async def generate(self, system_prompt: str, user_prompt: str) -> LLMResult:
        del system_prompt, user_prompt
        self.calls += 1
        raise LLMUnavailableError(self.reason)


def make_settings(**overrides) -> Settings:
    values = {
        "env": "test",
        "log_level": "CRITICAL",
        "llm_provider": "mock",
        "cache_ttl_seconds": 60,
        "cache_max_entries": 10,
        "_env_file": None,
    }
    values.update(overrides)
    return Settings(**values)


@pytest.fixture
def stub_llm() -> StubLLMClient:
    return StubLLMClient()


@pytest.fixture
def client(stub_llm: StubLLMClient) -> TestClient:
    return TestClient(create_app(settings=make_settings(), llm_client=stub_llm))


def valid_payload(text: Optional[str] = None):
    return {
        "text": text
        or (
            "Сервис принимает длинный пользовательский текст. "
            "Модель формирует краткое содержание без выдуманных фактов. "
            "Результат возвращается клиенту в JSON-формате."
        ),
        "max_sentences": 2,
        "language": "ru",
    }
