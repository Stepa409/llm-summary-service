"""Public API schemas."""

from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator


class SummarizeRequest(BaseModel):
    """Text and summary constraints supplied by an API client."""

    text: str = Field(min_length=30, max_length=20_000)
    max_sentences: int = Field(default=3, ge=1, le=10)
    language: Literal["auto", "ru", "en"] = "auto"

    @field_validator("text")
    @classmethod
    def normalize_text(cls, value: str) -> str:
        value = value.strip()
        if len(value) < 30:
            raise ValueError("text must contain at least 30 non-whitespace characters")
        return value


class SummarizeResponse(BaseModel):
    request_id: str
    summary: str
    provider: str
    model: str
    degraded: bool
    fallback_reason: Optional[str] = None
    cached: bool
    processing_ms: float = Field(ge=0)


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"
    environment: str
    llm_provider: str
    cache_enabled: bool = True


class ErrorResponse(BaseModel):
    error: str
    request_id: str
