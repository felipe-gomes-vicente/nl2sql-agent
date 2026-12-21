"""Testes de contrato HTTP da API FastAPI (100% offline)."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest

from conftest import FakeSQLGenerator
from nl2sql_agent.config import Settings, get_settings
from nl2sql_agent.llm import LLMGenerationError
from nl2sql_agent.main import app, get_llm_generator
from nl2sql_agent.models import LLMPlan


@pytest.fixture(autouse=True)
def clear_dependency_overrides() -> Iterator[None]:
    """Garante isolamento de overrides entre testes."""
    yield
    app.dependency_overrides.clear()


def _settings_for(db_path: Path) -> Settings:
    return Settings(
        gemini_api_key="",
        database_path=db_path,
        max_rows=50,
        max_self_correction_retries=1,
    )


async def test_dashboard_and_static_assets() -> None:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        index_res = await client.get("/")
        css_res = await client.get("/static/styles.css")
        js_res = await client.get("/static/app.js")

    assert index_res.status_code == 200
    assert "text/html" in index_res.headers["content-type"]
    assert "NL2SQL Agent" in index_res.text
    assert css_res.status_code == 200
    assert js_res.status_code == 200


async def test_health_endpoint(temp_db_path: Path) -> None:
    app.dependency_overrides[get_settings] = lambda: _settings_for(temp_db_path)

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "dialect": "duckdb",
        "database_exists": True,
    }


async def test_schema_endpoint(temp_db_path: Path) -> None:
    app.dependency_overrides[get_settings] = lambda: _settings_for(temp_db_path)

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/schema")

    assert response.status_code == 200
    body = response.json()
    assert "Table orders:" in body["schema"]
    assert "Table customers:" in body["schema"]


async def test_schema_endpoint_missing_db_returns_503(tmp_path: Path) -> None:
    app.dependency_overrides[get_settings] = lambda: _settings_for(tmp_path / "missing.duckdb")

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/schema")

    assert response.status_code == 503


async def test_ask_endpoint_happy_path(temp_db_path: Path) -> None:
    fake_llm = FakeSQLGenerator(
        [
            LLMPlan(
                sql="SELECT category, COUNT(*) AS qtd FROM products GROUP BY category ORDER BY category",  # noqa: E501
                explanation="Conta produtos por categoria.",
                can_answer=True,
            )
        ]
    )
    app.dependency_overrides[get_settings] = lambda: _settings_for(temp_db_path)
    app.dependency_overrides[get_llm_generator] = lambda: fake_llm

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post("/ask", json={"question": "Quantos produtos por categoria?"})

    assert response.status_code == 200
    body = response.json()
    assert body["columns"] == ["category", "qtd"]
    assert body["row_count"] == 4
    assert body["tables_used"] == ["products"]
    assert body["attempts"] == 1
    assert "LIMIT 50" in body["sql"].upper()


async def test_ask_endpoint_unanswerable_returns_422(temp_db_path: Path) -> None:
    fake_llm = FakeSQLGenerator(
        [
            LLMPlan(
                sql="",
                explanation="Recusado por politica.",
                can_answer=False,
                reason="Coluna cpf e sensivel.",
            )
        ]
    )
    app.dependency_overrides[get_settings] = lambda: _settings_for(temp_db_path)
    app.dependency_overrides[get_llm_generator] = lambda: fake_llm

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post("/ask", json={"question": "Me passe o CPF dos clientes."})

    assert response.status_code == 422
    assert "cpf" in response.json()["detail"].lower()


async def test_ask_endpoint_guardrail_block_returns_400(temp_db_path: Path) -> None:
    fake_llm = FakeSQLGenerator(
        [
            LLMPlan(sql="DROP TABLE orders", explanation="t1", can_answer=True),
            LLMPlan(sql="DELETE FROM orders", explanation="t2", can_answer=True),
        ]
    )
    app.dependency_overrides[get_settings] = lambda: _settings_for(temp_db_path)
    app.dependency_overrides[get_llm_generator] = lambda: fake_llm

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post("/ask", json={"question": "Apague os pedidos."})

    assert response.status_code == 400


async def test_ask_endpoint_llm_error_returns_502(temp_db_path: Path) -> None:
    fake_llm = FakeSQLGenerator([LLMGenerationError("Falha simulada no provedor.")])
    app.dependency_overrides[get_settings] = lambda: _settings_for(temp_db_path)
    app.dependency_overrides[get_llm_generator] = lambda: fake_llm

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post("/ask", json={"question": "Qual o total de vendas?"})

    assert response.status_code == 502


async def test_ask_endpoint_missing_api_key_returns_503(temp_db_path: Path) -> None:
    app.dependency_overrides[get_settings] = lambda: _settings_for(temp_db_path)

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post("/ask", json={"question": "Qual o total de vendas?"})

    assert response.status_code == 503


async def test_ask_endpoint_short_question_returns_422(temp_db_path: Path) -> None:
    fake_llm = FakeSQLGenerator([])
    app.dependency_overrides[get_settings] = lambda: _settings_for(temp_db_path)
    app.dependency_overrides[get_llm_generator] = lambda: fake_llm

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post("/ask", json={"question": "oi"})

    assert response.status_code == 422
    assert fake_llm.calls == []
