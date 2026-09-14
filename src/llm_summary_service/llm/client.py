"""LLM protocol and OpenAI-compatible provider implementations."""

import asyncio
import logging
from dataclasses import dataclass
from typing import Any, Protocol

import httpx

from llm_summary_service.config import Settings

logger = logging.getLogger(__name__)


class LLMUnavailableError(RuntimeError):
    """Raised when an external model cannot return a usable response."""


@dataclass(frozen=True)
class LLMResult:
    text: str
    provider: str
    model: str


class LLMClient(Protocol):
    """Provider-independent asynchronous generation contract."""

    async def generate(self, system_prompt: str, user_prompt: str) -> LLMResult:
        """Generate a text response or raise LLMUnavailableError."""


class MockLLMClient:
    """Deterministic local provider used for zero-secret development and demos."""

    async def generate(self, system_prompt: str, user_prompt: str) -> LLMResult:
        del system_prompt
        source_text = user_prompt.rsplit("Текст:\n", maxsplit=1)[-1].strip()
        compact = " ".join(source_text.split())
        if len(compact) > 600:
            compact = compact[:597].rsplit(" ", maxsplit=1)[0] + "..."
        return LLMResult(text=compact, provider="mock", model="mock-deterministic-v1")


class OpenAICompatibleClient:
    """HTTP adapter for OpenAI-compatible chat completion APIs."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    async def generate(self, system_prompt: str, user_prompt: str) -> LLMResult:
        api_key = self._settings.llm_api_key.get_secret_value()
        if not api_key:
            raise LLMUnavailableError("provider API key is not configured")

        payload: dict[str, Any] = {
            "model": self._settings.llm_model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": 0.2,
        }
        headers = {"Authorization": "Bearer " + api_key}
        last_error = "provider request failed"

        async with httpx.AsyncClient(timeout=self._settings.llm_timeout_seconds) as client:
            for attempt in range(self._settings.llm_max_retries + 1):
                try:
                    response = await client.post(
                        self._settings.llm_base_url + "/chat/completions",
                        headers=headers,
                        json=payload,
                    )
                    response.raise_for_status()
                    data = response.json()
                    content = data["choices"][0]["message"]["content"]
                    if not isinstance(content, str) or not content.strip():
                        raise ValueError("provider returned empty content")
                    return LLMResult(
                        text=content,
                        provider="openai-compatible",
                        model=self._settings.llm_model,
                    )
                except httpx.HTTPStatusError as exc:
                    status = exc.response.status_code
                    last_error = "provider returned HTTP " + str(status)
                    retryable = status == 429 or status >= 500
                    logger.error(
                        "llm_http_error",
                        extra={"event": "llm_http_error", "attempt": attempt + 1, "status": status},
                    )
                    if not retryable:
                        break
                except (httpx.TimeoutException, httpx.NetworkError) as exc:
                    last_error = type(exc).__name__
                    logger.error(
                        "llm_network_error",
                        extra={
                            "event": "llm_network_error",
                            "attempt": attempt + 1,
                            "error_type": type(exc).__name__,
                        },
                    )
                except (KeyError, IndexError, TypeError, ValueError) as exc:
                    last_error = type(exc).__name__
                    logger.error(
                        "llm_invalid_response",
                        extra={"event": "llm_invalid_response", "error_type": type(exc).__name__},
                    )
                    break

                if attempt < self._settings.llm_max_retries:
                    await asyncio.sleep(min(0.25 * (2**attempt), 2.0))

        raise LLMUnavailableError(last_error)


def build_llm_client(settings: Settings) -> LLMClient:
    if settings.llm_provider == "mock":
        return MockLLMClient()
    return OpenAICompatibleClient(settings)
