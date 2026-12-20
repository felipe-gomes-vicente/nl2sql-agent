"""Camada de acesso somente leitura ao DuckDB."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import duckdb


def get_readonly_connection(db_path: Path) -> duckdb.DuckDBPyConnection:
    """Abre uma conexao DuckDB em modo estritamente somente leitura."""
    if not db_path.exists():
        raise FileNotFoundError(
            f"Banco de dados nao encontrado em '{db_path}'. "
            "Execute 'python scripts/seed_db.py' para cria-lo."
        )
    return duckdb.connect(database=str(db_path), read_only=True)


def get_schema_summary(db_path: Path) -> str:
    """Extrai um resumo legivel das tabelas, colunas e tipos do schema main."""
    with get_readonly_connection(db_path) as conn:
        rows = conn.execute(
            """
            SELECT table_name, column_name, data_type
            FROM information_schema.columns
            WHERE table_schema = 'main'
            ORDER BY table_name, ordinal_position
            """
        ).fetchall()

    tables: dict[str, list[str]] = {}
    for table_name, column_name, data_type in rows:
        tables.setdefault(str(table_name), []).append(f"{column_name} ({data_type})")

    if not tables:
        return "Nenhuma tabela encontrada no schema 'main'."

    lines: list[str] = []
    for table_name, columns in tables.items():
        lines.append(f"Table {table_name}: {', '.join(columns)}")
    return "\n".join(lines)


def execute_readonly_query(
    db_path: Path,
    sql: str,
    max_rows: int,
) -> tuple[list[str], list[tuple[Any, ...]]]:
    """Executa uma consulta em conexao read-only e retorna (colunas, linhas)."""
    if max_rows < 1:
        raise ValueError("max_rows deve ser maior ou igual a 1.")

    with get_readonly_connection(db_path) as conn:
        cursor = conn.execute(sql)
        description = cursor.description
        if description is None:
            return [], []
        columns = [str(col[0]) for col in description]
        rows = cursor.fetchmany(max_rows)
        return columns, rows
