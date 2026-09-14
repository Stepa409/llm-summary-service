import httpx
import pytest

from llm_summary_service.config import Settings
from llm_summary_service.llm import LLMUnavailableError, MockLLMClient, OpenAICompatibleClient


@pytest.mark.asyncio
async def test_mock_client_is_deterministic() -> None:
    client = MockLLMClient()

    result = await client.generate("system", "instruction\nТекст:\nИсходный   текст для теста.")

    assert result.text == "Исходный текст для теста."
    assert result.provider == "mock"


@pytest.mark.asyncio
async def test_real_provider_without_key_fails_fast() -> None:
    settings = Settings(llm_provider="openai", llm_api_key="", _env_file=None)
    client = OpenAICompatibleClient(settings)

    with pytest.raises(LLMUnavailableError, match="API key"):
        await client.generate("system", "user")


def test_settings_reject_invalid_provider_url() -> None:
    with pytest.raises(ValueError, match="http"):
        Settings(llm_base_url="not-a-url", _env_file=None)


def test_timeout_exception_is_a_network_error() -> None:
    assert issubclass(httpx.TimeoutException, httpx.TransportError)
