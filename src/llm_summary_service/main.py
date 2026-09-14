"""Application factory and ASGI entry point."""

import logging
import uuid
from typing import Optional

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from llm_summary_service.api.routes import router
from llm_summary_service.cache import TTLCache
from llm_summary_service.config import Settings, get_settings
from llm_summary_service.llm import LLMClient, build_llm_client
from llm_summary_service.logging_config import configure_logging
from llm_summary_service.schemas import ErrorResponse
from llm_summary_service.services.summarizer import CachedSummary, SummarizationService

logger = logging.getLogger(__name__)


def create_app(
    settings: Optional[Settings] = None,
    llm_client: Optional[LLMClient] = None,
    cache: Optional[TTLCache[CachedSummary]] = None,
) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level)
    llm_client = llm_client or build_llm_client(settings)
    cache = cache or TTLCache(
        ttl_seconds=settings.cache_ttl_seconds,
        max_entries=settings.cache_max_entries,
    )

    application = FastAPI(
        title="LLM Summary Service",
        version="1.0.0",
        description="Fault-tolerant text summarization with an LLM and local fallback.",
    )
    application.state.settings = settings
    application.state.summary_service = SummarizationService(settings, llm_client, cache)

    @application.middleware("http")
    async def request_context(request: Request, call_next):
        request_id = request.headers.get("X-Request-ID", str(uuid.uuid4()))[:128]
        request.state.request_id = request_id
        response = await call_next(request)
        response.headers.setdefault("X-Request-ID", request_id)
        return response

    @application.exception_handler(Exception)
    async def unhandled_error(request: Request, exc: Exception) -> JSONResponse:
        request_id = getattr(request.state, "request_id", "unknown")
        logger.exception(
            "unhandled_error",
            extra={
                "event": "unhandled_error",
                "request_id": request_id,
                "error_type": type(exc).__name__,
            },
        )
        payload = ErrorResponse(error="internal server error", request_id=request_id)
        return JSONResponse(status_code=500, content=payload.model_dump())

    application.include_router(router)
    return application


app = create_app()
