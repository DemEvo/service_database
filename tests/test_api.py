from __future__ import annotations

import asyncio
from pathlib import Path

import httpx
import pytest

from app.config import Settings
from app.database import init_database
from app.main import create_app


AUTH = {"X-API-Token": "secret"}


def test_api_token_ignores_env_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("API_TOKEN", raising=False)
    env_file = tmp_path / ".env"
    env_file.write_text("API_TOKEN=from-file\nAPP_PORT=9001\n", encoding="utf-8")

    settings = Settings(_env_file=env_file)

    assert settings.app_port == 9001
    assert settings.api_token is None

    monkeypatch.setenv("API_TOKEN", "from-env")
    assert settings.api_token == "from-env"


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("API_TOKEN", "secret")
    settings = Settings(
        DB_URL=f"sqlite:///{tmp_path / 'test.db'}",
        ADMIN_USERNAME="admin",
        ADMIN_PASSWORD="admin",
        ADMIN_SECRET_KEY="test-secret",
    )
    app = create_app(settings)
    init_database(app.state.engine)
    try:
        yield ASGIClient(app)
    finally:
        app.state.engine.dispose()


class ASGIClient:
    def __init__(self, app) -> None:
        self.app = app

    def request(self, method: str, url: str, **kwargs) -> httpx.Response:
        async def send() -> httpx.Response:
            transport = httpx.ASGITransport(app=self.app)
            async with httpx.AsyncClient(
                transport=transport,
                base_url="http://testserver",
            ) as async_client:
                return await async_client.request(method, url, **kwargs)

        return asyncio.run(send())

    def get(self, url: str, **kwargs) -> httpx.Response:
        return self.request("GET", url, **kwargs)

    def post(self, url: str, **kwargs) -> httpx.Response:
        return self.request("POST", url, **kwargs)

    def patch(self, url: str, **kwargs) -> httpx.Response:
        return self.request("PATCH", url, **kwargs)


def _create_project(client: ASGIClient) -> dict:
    response = client.post(
        "/v1/projects",
        headers=AUTH,
        json={
            "slug": "idea-1",
            "title": "Idea 1",
            "raw_idea": "Build a neutral market intelligence workflow.",
            "domain": "b2b",
            "lang_config": {"output_language": "en"},
        },
    )
    assert response.status_code == 201
    return response.json()


def _create_run(client: ASGIClient) -> dict:
    project = _create_project(client)
    response = client.post("/v1/runs", headers=AUTH, json={"project_id": project["id"]})
    assert response.status_code == 201
    return response.json()


def test_health(client: ASGIClient) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "db": "ok"}


def test_write_auth_and_project_idempotency(client: ASGIClient) -> None:
    unauthorized = client.post(
        "/v1/projects",
        json={"slug": "idea-1", "title": "Idea 1", "raw_idea": "raw"},
    )
    assert unauthorized.status_code == 401
    assert unauthorized.json()["code"] == "unauthorized"

    project = _create_project(client)
    duplicate = client.post(
        "/v1/projects",
        headers=AUTH,
        json={"slug": "idea-1", "title": "Changed", "raw_idea": "changed"},
    )
    assert duplicate.status_code == 200
    assert duplicate.json()["id"] == project["id"]
    assert duplicate.json()["title"] == "Idea 1"


def test_run_lifecycle(client: ASGIClient) -> None:
    run = _create_run(client)

    patched = client.patch(
        f"/v1/runs/{run['id']}",
        headers=AUTH,
        json={
            "status": "running",
            "current_stage": 1,
            "increment_gatekeeper_retries": True,
        },
    )
    assert patched.status_code == 200
    body = patched.json()
    assert body["status"] == "running"
    assert body["current_stage"] == "1"
    assert body["gatekeeper_retries"] == 1
    assert body["started_at"] is not None

    awaiting = client.patch(
        f"/v1/runs/{run['id']}",
        headers=AUTH,
        json={"status": "awaiting_approval"},
    )
    assert awaiting.status_code == 200

    approved = client.post(f"/v1/runs/{run['id']}/approve", headers=AUTH)
    assert approved.status_code == 200
    assert approved.json()["status"] == "approved"
    assert approved.json()["approved_at"] is not None

    done = client.patch(
        f"/v1/runs/{run['id']}",
        headers=AUTH,
        json={"status": "done"},
    )
    assert done.status_code == 200
    rejected = client.post(f"/v1/runs/{run['id']}/reject", headers=AUTH)
    assert rejected.status_code == 409
    assert rejected.json()["code"] == "invalid_run_transition"


def test_bulk_facts_are_idempotent(client: ASGIClient) -> None:
    run = _create_run(client)
    payload = [
        {
            "fact_ref": "[F1]",
            "indicator": "Market size",
            "value": "99,2",
            "unit": "bn EUR",
            "source": "Example Research",
            "source_url": "https://example.com/market",
        },
        {
            "fact_ref": "[F2]",
            "indicator": "Growth",
            "value": "12%",
            "source": "Example Research",
        },
    ]
    headers = {**AUTH, "Idempotency-Key": "run-1-stage-facts"}

    first = client.post(f"/v1/runs/{run['id']}/facts/bulk", headers=headers, json=payload)
    assert first.status_code == 201
    assert len(first.json()) == 2

    replay = client.post(f"/v1/runs/{run['id']}/facts/bulk", headers=headers, json=payload)
    assert replay.status_code == 201
    assert [item["id"] for item in replay.json()] == [item["id"] for item in first.json()]

    listed = client.get(f"/v1/runs/{run['id']}/facts")
    assert listed.status_code == 200
    assert len(listed.json()) == 2

    conflict = client.post(
        f"/v1/runs/{run['id']}/facts/bulk",
        headers=headers,
        json=[{**payload[0], "value": "different"}],
    )
    assert conflict.status_code == 409
    assert conflict.json()["code"] == "idempotency_conflict"


def test_competitor_filter_and_upsert_by_ref(client: ASGIClient) -> None:
    run = _create_run(client)
    payload = [
        {
            "competitor_ref": "[C1]",
            "name": "Acme",
            "utp": "Fast reports",
            "pricing_model": "Subscription",
            "audience": "Founders",
            "source_url": "https://example.com/acme",
            "is_aggregator": False,
        },
        {
            "competitor_ref": "[C2]",
            "name": "Aggregator",
            "utp": "Directory",
            "pricing_model": "Free",
            "audience": "Operators",
            "is_aggregator": True,
        },
    ]
    response = client.post(
        f"/v1/runs/{run['id']}/competitors/bulk",
        headers=AUTH,
        json=payload,
    )
    assert response.status_code == 201

    update = client.post(
        f"/v1/runs/{run['id']}/competitors/bulk",
        headers=AUTH,
        json=[{**payload[0], "pricing_model": "Enterprise"}],
    )
    assert update.status_code == 201
    assert update.json()[0]["pricing_model"] == "Enterprise"

    aggregators = client.get(f"/v1/runs/{run['id']}/competitors?is_aggregator=true")
    assert aggregators.status_code == 200
    assert len(aggregators.json()) == 1
    assert aggregators.json()[0]["name"] == "Aggregator"


def test_reports_and_full_run_state(client: ASGIClient) -> None:
    run = _create_run(client)
    report = client.post(
        f"/v1/runs/{run['id']}/reports",
        headers=AUTH,
        json={
            "kind": "opportunity",
            "content": "# Opportunity\n\nCanonical markdown.",
            "language": "en",
            "status": "validated",
        },
    )
    assert report.status_code == 201

    export = client.get(f"/v1/reports/{report.json()['id']}/export?format=md")
    assert export.status_code == 200
    assert "# Opportunity" in export.text
    assert export.headers["content-type"].startswith("text/markdown")

    full_state = client.get(f"/v1/runs/{run['id']}")
    assert full_state.status_code == 200
    assert full_state.json()["project"]["slug"] == "idea-1"
    assert len(full_state.json()["reports"]) == 1


def test_error_contract(client: ASGIClient) -> None:
    response = client.get("/v1/runs/999")
    assert response.status_code == 404
    assert response.json() == {"detail": "Run not found.", "code": "run_not_found"}
