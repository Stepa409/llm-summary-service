"""Summarization pipeline: prompt, provider, post-processing and fallback."""

import hashlib
import json
import logging
import re
import time
from dataclasses import dataclass
from typing import Optional

from llm_summary_service.cache import TTLCache
from llm_summary_service.config import Settings
from llm_summary_service.llm import LLMClient, LLMUnavailableError
from llm_summary_service.schemas import SummarizeRequest, SummarizeResponse

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class CachedSummary:
    summary: str
    provider: str
    model: str


def build_prompts(payload: SummarizeRequest) -> tuple[str, str]:
    language_hint = {
        "auto": "Use the same language as the source text.",
        "ru": "Write the summary in Russian.",
        "en": "Write the summary in English.",
    }[payload.language]
    system_prompt = (
        "You are a careful text summarizer. Preserve facts, names, numbers and causal links. "
        "Do not invent information and do not add headings or commentary. " + language_hint
    )
    user_prompt = (
        f"Summarize the text in no more than {payload.max_sentences} sentences.\n\n"
        f"Текст:\n{payload.text}"
    )
    return system_prompt, user_prompt


def clean_summary(value: str) -> str:
    """Remove common model wrappers and normalize whitespace."""

    value = value.strip()
    value = re.sub(r"^```(?:text|markdown)?\s*", "", value, flags=re.IGNORECASE)
    value = re.sub(r"\s*```$", "", value)
    value = re.sub(r"^(?:summary|резюме|краткое содержание)\s*:\s*", "", value, flags=re.I)
    value = re.sub(r"\s+", " ", value).strip()
    if not value:
        raise LLMUnavailableError("provider returned an empty summary")
    return value


def limit_sentences(value: str, max_sentences: int) -> str:
    """Enforce the public response limit even if a provider ignores the prompt."""

    sentences = re.split(r"(?<=[.!?])\s+", value)
    return " ".join(sentences[:max_sentences]).strip()


def fallback_summary(text: str, max_sentences: int) -> str:
    """Return a deterministic extractive summary without external dependencies."""

    normalized = re.sub(r"\s+", " ", text).strip()
    sentences = re.split(r"(?<=[.!?])\s+", normalized)
    selected = " ".join(sentences[:max_sentences]).strip()
    if len(selected) <= 1_200:
        return selected
    shortened = selected[:1_197].rsplit(" ", maxsplit=1)[0]
    return shortened + "..."


class SummarizationService:
    def __init__(
        self,
        settings: Settings,
        llm_client: LLMClient,
        cache: TTLCache[CachedSummary],
    ) -> None:
        self._settings = settings
        self._llm_client = llm_client
        self._cache = cache

    def _cache_key(self, payload: SummarizeRequest) -> str:
        raw_key = json.dumps(
            {
                "text": payload.text,
                "max_sentences": payload.max_sentences,
                "language": payload.language,
                "provider": self._settings.llm_provider,
                "model": self._settings.llm_model,
            },
            sort_keys=True,
            ensure_ascii=False,
        )
        return hashlib.sha256(raw_key.encode("utf-8")).hexdigest()

    async def summarize(self, payload: SummarizeRequest, request_id: str) -> SummarizeResponse:
        started_at = time.perf_counter()
        key = self._cache_key(payload)
        cached = await self._cache.get(key)
        if cached is not None:
            logger.info(
                "cache_hit",
                extra={"event": "cache_hit", "request_id": request_id, "cache_key": key[:12]},
            )
            return self._response(
                request_id=request_id,
                summary=cached.summary,
                provider=cached.provider,
                model=cached.model,
                degraded=False,
                fallback_reason=None,
                cached=True,
                started_at=started_at,
            )

        logger.info(
            "cache_miss",
            extra={"event": "cache_miss", "request_id": request_id, "cache_key": key[:12]},
        )
        system_prompt, user_prompt = build_prompts(payload)
        logger.info(
            "prompt_built",
            extra={
                "event": "prompt_built",
                "request_id": request_id,
                "prompt_characters": len(system_prompt) + len(user_prompt),
            },
        )

        try:
            result = await self._llm_client.generate(system_prompt, user_prompt)
            summary = limit_sentences(clean_summary(result.text), payload.max_sentences)
            logger.info(
                "llm_response_received",
                extra={
                    "event": "llm_response_received",
                    "request_id": request_id,
                    "provider": result.provider,
                    "response_characters": len(summary),
                },
            )
            await self._cache.set(
                key,
                CachedSummary(summary=summary, provider=result.provider, model=result.model),
            )
            return self._response(
                request_id=request_id,
                summary=summary,
                provider=result.provider,
                model=result.model,
                degraded=False,
                fallback_reason=None,
                cached=False,
                started_at=started_at,
            )
        except LLMUnavailableError as exc:
            reason = str(exc)
            logger.error(
                "llm_fallback_activated",
                extra={
                    "event": "llm_fallback_activated",
                    "request_id": request_id,
                    "reason": reason,
                },
            )
            return self._response(
                request_id=request_id,
                summary=fallback_summary(payload.text, payload.max_sentences),
                provider="local-fallback",
                model="extractive-v1",
                degraded=True,
                fallback_reason=reason,
                cached=False,
                started_at=started_at,
            )

    @staticmethod
    def _response(
        *,
        request_id: str,
        summary: str,
        provider: str,
        model: str,
        degraded: bool,
        fallback_reason: Optional[str],
        cached: bool,
        started_at: float,
    ) -> SummarizeResponse:
        return SummarizeResponse(
            request_id=request_id,
            summary=summary,
            provider=provider,
            model=model,
            degraded=degraded,
            fallback_reason=fallback_reason,
            cached=cached,
            processing_ms=round((time.perf_counter() - started_at) * 1_000, 3),
        )
