"""Testes do orquestrador NL2SQLAgent e self-correction."""

from __future__ import annotations

import json
import logging
from pathlib import Path

import duckdb
import pytest

from conftest import FakeSQLGenerator
from nl2sql_agent.agent import NL2SQLAgent, UnanswerableQuestionError
from nl2sql_agent.guardrails import SQLGuardrailError
from nl2sql_agent.models import LLMPlan


def test_agent_happy_path_and_structured_log(
    temp_db_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    llm = FakeSQLGenerator(
        [
            LLMPlan(
                sql="SELECT status, COUNT(*) AS qtd FROM orders GROUP BY status ORDER BY status",
                explanation="Conta pedidos agrupados por status.",
                can_answer=True,
            )
        ]
    )
    agent = NL2SQLAgent(db_path=temp_db_path, llm=llm, max_rows=50, max_retries=1)

    with caplog.at_level(logging.INFO, logger="nl2sql_agent"):
        response = agent.ask("Quantos pedidos existem por status?")

    assert response.attempts == 1
    assert response.columns == ["status", "qtd"]
    assert response.row_count == 4
    assert response.truncated is False
    assert response.tables_used == ["orders"]
    assert "LIMIT 50" in response.sql.upper()
    assert len(llm.calls) == 1
    assert llm.calls[0]["error_feedback"] is None

    log_payload = json.loads(caplog.records[-1].message)
    assert log_payload["event"] == "nl2sql.ask"
    assert log_payload["attempts"] == 1
    assert log_payload["row_count"] == 4
    assert log_payload["tables_selected"] == ["orders"]
    assert log_payload["guardrail_blocked"] is False
    assert log_payload["status"] == "ok"


def test_agent_self_corrects_after_db_error(temp_db_path: Path) -> None:
    llm = FakeSQLGenerator(
        [
            LLMPlan(
                sql="SELECT coluna_inexistente FROM orders",
                explanation="Primeira tentativa com coluna errada.",
                can_answer=True,
            ),
            LLMPlan(
                sql="SELECT order_id, status FROM orders ORDER BY order_id",
                explanation="Tentativa corrigida.",
                can_answer=True,
            ),
        ]
    )
    agent = NL2SQLAgent(db_path=temp_db_path, llm=llm, max_rows=5, max_retries=1)

    response = agent.ask("Liste os 5 primeiros pedidos.")

    assert response.attempts == 2
    assert response.row_count == 5
    assert response.truncated is True
    assert len(llm.calls) == 2
    assert llm.calls[1]["error_feedback"] is not None
    assert "coluna_inexistente" in llm.calls[1]["error_feedback"]


def test_agent_self_corrects_after_guardrail_error(temp_db_path: Path) -> None:
    llm = FakeSQLGenerator(
        [
            LLMPlan(
                sql="SELECT * FROM products",
                explanation="Tentativa com projecao *.",
                can_answer=True,
            ),
            LLMPlan(
                sql="SELECT product_id, product_name FROM products ORDER BY product_id",
                explanation="Projecao explicita segura.",
                can_answer=True,
            ),
        ]
    )
    agent = NL2SQLAgent(db_path=temp_db_path, llm=llm, max_rows=10, max_retries=1)

    response = agent.ask("Liste os produtos.")

    assert response.attempts == 2
    assert response.columns == ["product_id", "product_name"]
    assert response.row_count == 8
    assert llm.calls[1]["error_feedback"] is not None
    assert "*" in llm.calls[1]["error_feedback"]


def test_agent_exhausts_retries_on_db_error(temp_db_path: Path) -> None:
    llm = FakeSQLGenerator(
        [
            LLMPlan(sql="SELECT bad_col_1 FROM orders", explanation="t1", can_answer=True),
            LLMPlan(sql="SELECT bad_col_2 FROM orders", explanation="t2", can_answer=True),
        ]
    )
    agent = NL2SQLAgent(db_path=temp_db_path, llm=llm, max_rows=10, max_retries=1)

    with pytest.raises(duckdb.Error):
        agent.ask("Pergunta que sempre falha no SQL.")

    assert len(llm.calls) == 2


def test_agent_exhausts_retries_on_guardrail_error(temp_db_path: Path) -> None:
    llm = FakeSQLGenerator(
        [
            LLMPlan(sql="SELECT email FROM customers", explanation="t1", can_answer=True),
            LLMPlan(sql="SELECT cpf FROM customers", explanation="t2", can_answer=True),
        ]
    )
    agent = NL2SQLAgent(db_path=temp_db_path, llm=llm, max_rows=10, max_retries=1)

    with pytest.raises(SQLGuardrailError, match="sensivel"):
        agent.ask("Quero o email e cpf dos clientes.")

    assert len(llm.calls) == 2


def test_agent_raises_unanswerable_without_retry(temp_db_path: Path) -> None:
    llm = FakeSQLGenerator(
        [
            LLMPlan(
                sql="",
                explanation="Nao e possivel responder.",
                can_answer=False,
                reason="Colunas solicitadas sao sensiveis.",
            )
        ]
    )
    agent = NL2SQLAgent(db_path=temp_db_path, llm=llm, max_rows=10, max_retries=1)

    with pytest.raises(UnanswerableQuestionError, match="sensiveis"):
        agent.ask("Qual o email dos clientes?")

    assert len(llm.calls) == 1


def test_agent_excludes_cte_names_from_tables_used(temp_db_path: Path) -> None:
    sql = """
    WITH paid_orders AS (
        SELECT customer_id, total_amount FROM orders WHERE status = 'paid'
    )
    SELECT c.segment, SUM(po.total_amount) AS revenue
    FROM paid_orders po
    JOIN customers c ON c.customer_id = po.customer_id
    GROUP BY c.segment
    ORDER BY revenue DESC
    """
    llm = FakeSQLGenerator([LLMPlan(sql=sql, explanation="Receita por segmento.", can_answer=True)])
    agent = NL2SQLAgent(db_path=temp_db_path, llm=llm, max_rows=20, max_retries=1)

    response = agent.ask("Qual a receita paga por segmento?")

    assert response.tables_used == ["customers", "orders"]
