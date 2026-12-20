"""Fixtures compartilhadas para testes 100% offline."""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path

import duckdb
import pytest

from nl2sql_agent.llm import SQLGenerator
from nl2sql_agent.models import LLMPlan

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SEED_SQL_PATH = PROJECT_ROOT / "data" / "seed.sql"


class FakeSQLGenerator(SQLGenerator):
    """Fake deterministico de SQLGenerator que registra chamadas e feedback."""

    def __init__(self, plans: Iterable[LLMPlan | Exception]) -> None:
        self._plans = list(plans)
        self.calls: list[dict[str, str | None]] = []

    def generate_sql(
        self,
        question: str,
        schema: str,
        error_feedback: str | None = None,
    ) -> LLMPlan:
        self.calls.append(
            {
                "question": question,
                "schema": schema,
                "error_feedback": error_feedback,
            }
        )
        if not self._plans:
            raise AssertionError("FakeSQLGenerator chamado mais vezes do que o esperado.")
        item = self._plans.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


@pytest.fixture
def temp_db_path(tmp_path: Path) -> Path:
    """Cria um banco DuckDB temporario populado com data/seed.sql."""
    db_path = tmp_path / "test_analytics.duckdb"
    sql_script = SEED_SQL_PATH.read_text(encoding="utf-8")
    with duckdb.connect(str(db_path)) as conn:
        conn.execute(sql_script)
    return db_path
