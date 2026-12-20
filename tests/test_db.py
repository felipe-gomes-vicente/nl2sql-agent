"""Testes da camada de acesso somente leitura ao DuckDB."""

from __future__ import annotations

from pathlib import Path

import duckdb
import pytest

from nl2sql_agent.db import (
    execute_readonly_query,
    get_readonly_connection,
    get_schema_summary,
)


def test_get_schema_summary_lists_all_seeded_tables(temp_db_path: Path) -> None:
    summary = get_schema_summary(temp_db_path)
    for table in ("customers", "products", "orders", "order_items", "payments"):
        assert f"Table {table}:" in summary
    assert "email (VARCHAR)" in summary
    assert "cpf (VARCHAR)" in summary


def test_get_readonly_connection_rejects_missing_database(tmp_path: Path) -> None:
    missing = tmp_path / "nao_existe.duckdb"
    with pytest.raises(FileNotFoundError, match="seed_db.py"):
        get_readonly_connection(missing)


def test_readonly_connection_refuses_write_operations(temp_db_path: Path) -> None:
    with get_readonly_connection(temp_db_path) as conn, pytest.raises(duckdb.Error):
        conn.execute("DELETE FROM orders WHERE order_id = 1001")


def test_execute_readonly_query_returns_columns_and_limited_rows(temp_db_path: Path) -> None:
    columns, rows = execute_readonly_query(
        temp_db_path,
        "SELECT product_id, product_name FROM products ORDER BY product_id",
        max_rows=3,
    )
    assert columns == ["product_id", "product_name"]
    assert len(rows) == 3
    assert rows[0][0] == 101


def test_execute_readonly_query_rejects_invalid_max_rows(temp_db_path: Path) -> None:
    with pytest.raises(ValueError, match="max_rows"):
        execute_readonly_query(temp_db_path, "SELECT 1", max_rows=0)
