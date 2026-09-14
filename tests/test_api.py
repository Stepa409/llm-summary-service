from fastapi.testclient import TestClient

from llm_summary_service.main import create_app
from tests.conftest import FailingLLMClient, make_settings, valid_payload


def test_health_exposes_safe_runtime_metadata(client: TestClient) -> None:
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "environment": "test",
        "llm_provider": "mock",
        "cache_enabled": True,
    }
    assert "api_key" not in response.text


def test_successful_summary_is_cleaned_and_correlated(client: TestClient) -> None:
    response = client.post(
        "/v1/summarize",
        json=valid_payload(),
        headers={"X-Request-ID": "test-request-123"},
    )

    assert response.status_code == 200
    assert response.headers["x-request-id"] == "test-request-123"
    body = response.json()
    assert body["request_id"] == "test-request-123"
    assert body["summary"] == "Проверенное краткое содержание."
    assert body["provider"] == "stub"
    assert body["degraded"] is False
    assert body["cached"] is False


def test_repeated_request_uses_cache(client: TestClient, stub_llm) -> None:
    first = client.post("/v1/summarize", json=valid_payload())
    second = client.post("/v1/summarize", json=valid_payload())

    assert first.status_code == 200
    assert first.json()["cached"] is False
    assert second.status_code == 200
    assert second.json()["cached"] is True
    assert stub_llm.calls == 1


def test_invalid_input_returns_422(client: TestClient) -> None:
    response = client.post("/v1/summarize", json={"text": "слишком коротко"})

    assert response.status_code == 422
    assert response.json()["detail"][0]["type"] in {"string_too_short", "value_error"}


def test_provider_failure_returns_local_fallback() -> None:
    failing_llm = FailingLLMClient()
    client = TestClient(create_app(settings=make_settings(), llm_client=failing_llm))

    response = client.post("/v1/summarize", json=valid_payload())

    assert response.status_code == 200
    assert response.headers["x-degraded-mode"] == "true"
    body = response.json()
    assert body["degraded"] is True
    assert body["provider"] == "local-fallback"
    assert body["fallback_reason"] == "simulated network outage"
    assert body["summary"].endswith("фактов.")
    assert failing_llm.calls == 1
