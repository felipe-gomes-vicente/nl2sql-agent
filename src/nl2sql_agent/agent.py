"""Orquestrador NL2SQL com guardrails AST, self-correction e observabilidade."""

from __future__ import annotations

import json
import logging
import time
import uuid
from pathlib import Path

import duckdb
import sqlglot
from opentelemetry import trace
from sqlglot import exp

from nl2sql_agent.db import execute_readonly_query, get_schema_summary
from nl2sql_agent.guardrails import (
    DEFAULT_SENSITIVE_COLUMNS,
    SQLGuardrailError,
    validate_and_rewrite_sql,
)
from nl2sql_agent.llm import SQLGenerator
from nl2sql_agent.models import AskResponse

logger = logging.getLogger("nl2sql_agent")
tracer = trace.get_tracer(__name__)


class UnanswerableQuestionError(ValueError):
    """Erro levantado quando o LLM indica que a pergunta nao pode ser respondida."""


def _extract_tables_used(sql: str, dialect: str) -> list[str]:
    """Extrai nomes unicos das tabelas fisicas referenciadas na consulta."""
    try:
        parsed = sqlglot.parse_one(sql, read=dialect)
    except Exception:
        return []

    cte_names = {cte.alias_or_name.lower() for cte in parsed.find_all(exp.CTE) if cte.alias_or_name}
    tables = {
        table.name
        for table in parsed.find_all(exp.Table)
        if table.name and table.name.lower() not in cte_names
    }
    return sorted(tables)


def _emit_structured_log(
    *,
    request_id: str,
    dialect: str,
    tables_used: list[str],
    attempts: int,
    row_count: int,
    guardrail_blocked: bool,
    latency_ms: float,
    status: str,
) -> None:
    """Emite log estruturado em JSON sem credenciais nem valores de linhas."""
    payload = {
        "event": "nl2sql.ask",
        "request_id": request_id,
        "dialect": dialect,
        "tables_selected": tables_used,
        "attempts": attempts,
        "row_count": row_count,
        "guardrail_blocked": guardrail_blocked,
        "latency_ms": latency_ms,
        "status": status,
    }
    logger.info(json.dumps(payload, ensure_ascii=False))


class NL2SQLAgent:
    """Executa o fluxo NL2SQL completo com self-correction limitada."""

    def __init__(
        self,
        db_path: Path,
        llm: SQLGenerator,
        max_rows: int = 100,
        max_retries: int = 1,
        dialect: str = "duckdb",
        sensitive_columns: frozenset[str] = DEFAULT_SENSITIVE_COLUMNS,
    ) -> None:
        if max_rows < 1:
            raise ValueError("max_rows deve ser maior ou igual a 1.")
        if max_retries < 0:
            raise ValueError("max_retries nao pode ser negativo.")

        self._db_path = db_path
        self._llm = llm
        self._max_rows = max_rows
        self._max_retries = max_retries
        self._dialect = dialect
        self._sensitive_columns = sensitive_columns

    def ask(self, question: str) -> AskResponse:
        """Traduz pergunta em SQL seguro, executa em modo read-only e retorna resposta."""
        request_id = str(uuid.uuid4())
        started_at = time.perf_counter()
        guardrail_blocked = False
        tables_used: list[str] = []

        with tracer.start_as_current_span("schema.select"):
            schema = get_schema_summary(self._db_path)

        max_attempts = 1 + self._max_retries
        error_feedback: str | None = None
        last_error: Exception | None = None

        for attempt in range(1, max_attempts + 1):
            with tracer.start_as_current_span("llm.generate_sql") as span:
                span.set_attribute("attempt", attempt)
                plan = self._llm.generate_sql(
                    question=question,
                    schema=schema,
                    error_feedback=error_feedback,
                )

            if not plan.can_answer:
                latency_ms = round((time.perf_counter() - started_at) * 1000, 2)
                _emit_structured_log(
                    request_id=request_id,
                    dialect=self._dialect,
                    tables_used=[],
                    attempts=attempt,
                    row_count=0,
                    guardrail_blocked=guardrail_blocked,
                    latency_ms=latency_ms,
                    status="unanswerable",
                )
                reason = plan.reason or "A pergunta nao pode ser respondida com o schema atual."
                raise UnanswerableQuestionError(reason)

            try:
                with tracer.start_as_current_span("sql.guardrail_validate"):
                    safe_sql = validate_and_rewrite_sql(
                        sql=plan.sql,
                        max_rows=self._max_rows,
                        sensitive_columns=self._sensitive_columns,
                        dialect=self._dialect,
                    )
            except SQLGuardrailError as exc:
                guardrail_blocked = True
                last_error = exc
                error_feedback = str(exc)
                if attempt < max_attempts:
                    with tracer.start_as_current_span("agent.self_correction") as corr_span:
                        corr_span.set_attribute("reason", "guardrail")
                        corr_span.set_attribute("next_attempt", attempt + 1)
                    continue
                break

            tables_used = _extract_tables_used(safe_sql, self._dialect)

            try:
                with tracer.start_as_current_span("db.execute_readonly"):
                    columns, raw_rows = execute_readonly_query(
                        db_path=self._db_path,
                        sql=safe_sql,
                        max_rows=self._max_rows,
                    )
            except duckdb.Error as exc:
                last_error = exc
                error_feedback = f"Erro ao executar SQL no banco: {exc}"
                if attempt < max_attempts:
                    with tracer.start_as_current_span("agent.self_correction") as corr_span:
                        corr_span.set_attribute("reason", "db_error")
                        corr_span.set_attribute("next_attempt", attempt + 1)
                    continue
                break

            rows = [list(row) for row in raw_rows]
            latency_ms = round((time.perf_counter() - started_at) * 1000, 2)
            _emit_structured_log(
                request_id=request_id,
                dialect=self._dialect,
                tables_used=tables_used,
                attempts=attempt,
                row_count=len(rows),
                guardrail_blocked=guardrail_blocked,
                latency_ms=latency_ms,
                status="ok",
            )
            return AskResponse(
                question=question,
                sql=safe_sql,
                explanation=plan.explanation,
                columns=columns,
                rows=rows,
                row_count=len(rows),
                truncated=len(rows) >= self._max_rows,
                tables_used=tables_used,
                attempts=attempt,
                latency_ms=latency_ms,
            )

        latency_ms = round((time.perf_counter() - started_at) * 1000, 2)
        _emit_structured_log(
            request_id=request_id,
            dialect=self._dialect,
            tables_used=tables_used,
            attempts=max_attempts,
            row_count=0,
            guardrail_blocked=guardrail_blocked,
            latency_ms=latency_ms,
            status="error",
        )
        if last_error is not None:
            raise last_error
        raise RuntimeError("Falha inesperada ao processar a pergunta.")
