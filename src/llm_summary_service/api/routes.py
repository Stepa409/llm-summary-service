"""FastAPI endpoints kept thin over the business service."""

import logging

from fastapi import APIRouter, Request, Response

from llm_summary_service.schemas import HealthResponse, SummarizeRequest, SummarizeResponse

logger = logging.getLogger(__name__)
router = APIRouter()


@router.get("/health", response_model=HealthResponse, tags=["operations"])
async def health(request: Request) -> HealthResponse:
    settings = request.app.state.settings
    return HealthResponse(environment=settings.env, llm_provider=settings.llm_provider)


@router.post("/v1/summarize", response_model=SummarizeResponse, tags=["summarization"])
async def summarize(
    payload: SummarizeRequest,
    request: Request,
    response: Response,
) -> SummarizeResponse:
    request_id = request.state.request_id
    logger.info(
        "request_accepted",
        extra={
            "event": "request_accepted",
            "request_id": request_id,
            "text_characters": len(payload.text),
            "max_sentences": payload.max_sentences,
        },
    )
    result = await request.app.state.summary_service.summarize(payload, request_id)
    response.headers["X-Request-ID"] = request_id
    if result.degraded:
        response.headers["X-Degraded-Mode"] = "true"
    return result
