import pytest

from llm_summary_service.llm import LLMUnavailableError
from llm_summary_service.schemas import SummarizeRequest
from llm_summary_service.services.summarizer import (
    build_prompts,
    clean_summary,
    fallback_summary,
    limit_sentences,
)


def test_build_prompts_contains_constraints_without_mutating_text() -> None:
    payload = SummarizeRequest(
        text="Это достаточно длинный исходный текст для проверки формирования промпта.",
        max_sentences=4,
        language="ru",
    )

    system, user = build_prompts(payload)

    assert "Russian" in system
    assert "no more than 4 sentences" in user
    assert payload.text in user


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("```text\nSummary: Useful result.\n```", "Useful result."),
        ("Резюме:   Полезный   результат. ", "Полезный результат."),
    ],
)
def test_clean_summary_removes_wrappers(raw: str, expected: str) -> None:
    assert clean_summary(raw) == expected


def test_clean_summary_rejects_empty_provider_response() -> None:
    with pytest.raises(LLMUnavailableError):
        clean_summary("```\n   ```")


def test_sentence_limit_is_enforced_after_provider_response() -> None:
    value = "Первое предложение. Второе предложение! Лишнее третье предложение."

    assert limit_sentences(value, 2) == "Первое предложение. Второе предложение!"


def test_fallback_respects_sentence_limit() -> None:
    text = "Первое важное предложение. Второе важное предложение! Третье предложение?"

    assert fallback_summary(text, 2) == "Первое важное предложение. Второе важное предложение!"
