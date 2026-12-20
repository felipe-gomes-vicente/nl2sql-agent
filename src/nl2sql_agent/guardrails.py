"""Validacao de seguranca e reescrita de SQL via AST (sqlglot)."""

from __future__ import annotations

from collections.abc import Collection

import sqlglot
from sqlglot import TokenType, exp
from sqlglot.errors import ParseError, TokenError
from sqlglot.tokens import Tokenizer

DEFAULT_SENSITIVE_COLUMNS: frozenset[str] = frozenset(
    {"email", "cpf", "password_hash", "telefone", "token"}
)

_FORBIDDEN_NODE_NAMES: tuple[str, ...] = (
    "Drop",
    "Delete",
    "Update",
    "Insert",
    "Merge",
    "Create",
    "Alter",
    "Truncate",
    "TruncateTable",
    "Command",
    "Pragma",
    "Copy",
    "Attach",
    "Detach",
    "Export",
    "Import",
    "Transaction",
    "Commit",
    "Rollback",
    "Grant",
    "Revoke",
    "Set",
    "Use",
    "LoadData",
    "Call",
)

FORBIDDEN_NODES: tuple[type[exp.Expr], ...] = tuple(
    node_cls
    for name in _FORBIDDEN_NODE_NAMES
    if isinstance(node_cls := getattr(exp, name, None), type) and issubclass(node_cls, exp.Expr)
)

ALLOWED_ROOT_NODES: tuple[type[exp.Expr], ...] = (exp.Select, exp.SetOperation)


class SQLGuardrailError(ValueError):
    """Erro levantado quando uma consulta SQL viola politicas de seguranca."""


def _validate_single_statement_tokens(sql: str, dialect: str) -> None:
    """Rejeita multiplos statements ou separadores ';' ambiguos."""
    try:
        tokens = Tokenizer(dialect=dialect).tokenize(sql)
    except TokenError as exc:
        raise SQLGuardrailError(f"Erro lexico ao analisar SQL: {exc}") from exc

    semicolons = [idx for idx, tok in enumerate(tokens) if tok.token_type == TokenType.SEMICOLON]
    if not semicolons:
        return

    if len(semicolons) > 1 or semicolons[0] != len(tokens) - 1:
        raise SQLGuardrailError(
            "Apenas um unico statement SQL e permitido (multiplos ';' detectados)."
        )


def _check_forbidden_nodes(statement: exp.Expr) -> None:
    """Bloqueia qualquer no de DDL, DML, administracao ou transacao na AST."""
    for node in statement.walk():
        if isinstance(node, FORBIDDEN_NODES):
            raise SQLGuardrailError(
                f"Operacao SQL nao permitida detectada: {node.__class__.__name__}."
            )


def _check_star_projections(statement: exp.Expr) -> None:
    """Bloqueia projecoes '*' (exige colunas explicitas), preservando COUNT(*)."""
    for star in statement.find_all(exp.Star):
        if isinstance(star.parent, exp.Count):
            continue
        raise SQLGuardrailError(
            "Projecao '*' nao e permitida. Especifique explicitamente apenas colunas seguras."
        )


def _check_sensitive_columns(statement: exp.Expr, sensitive_columns: frozenset[str]) -> None:
    """Bloqueia referencias a colunas sensiveis em qualquer parte da consulta."""
    if not sensitive_columns:
        return

    for column in statement.find_all(exp.Column):
        col_name = column.name.lower()
        if col_name in sensitive_columns:
            raise SQLGuardrailError(
                f"Acesso a coluna sensivel '{col_name}' nao e permitido."
            )


def _apply_safe_limit(statement: exp.Expr, max_rows: int) -> exp.Expr:
    """Aplica ou limita a clausula LIMIT no statement raiz para no maximo max_rows."""
    limit_node = statement.args.get("limit")
    if limit_node is None:
        return statement.limit(max_rows, copy=False)  # type: ignore[attr-defined, no-any-return]

    if isinstance(limit_node, exp.Limit) and isinstance(limit_node.expression, exp.Neg):
        raise SQLGuardrailError("Clausula LIMIT nao pode ser negativa.")

    if isinstance(limit_node, exp.Limit) and isinstance(limit_node.expression, exp.Literal):
        raw_value = limit_node.expression.this
        try:
            current_limit = int(raw_value)
        except (TypeError, ValueError) as exc:
            raise SQLGuardrailError("Clausula LIMIT invalida: informe um numero inteiro.") from exc

        if current_limit < 0:
            raise SQLGuardrailError("Clausula LIMIT nao pode ser negativa.")
        if current_limit > max_rows:
            limit_node.set("expression", exp.Literal.number(max_rows))
        return statement

    raise SQLGuardrailError(
        "Clausula LIMIT deve usar um valor numerico literal."
    )


def validate_and_rewrite_sql(
    sql: str,
    max_rows: int = 100,
    sensitive_columns: Collection[str] | None = None,
    dialect: str = "duckdb",
) -> str:
    """Valida uma consulta SQL via AST e reescreve com LIMIT seguro.

    Regras aplicadas antes de qualquer execucao no banco:
    1. Rejeita SQL vazio ou com multiplos statements.
    2. Faz parse com sqlglot no dialeto informado (padrao: duckdb).
    3. Exige statement raiz SELECT (incluindo CTEs WITH ... SELECT e UNION/INTERSECT/EXCEPT).
    4. Bloqueia nos de DDL/DML/administracao em toda a arvore AST.
    5. Bloqueia projecoes '*' (exceto COUNT(*)) e referencias a colunas sensiveis.
    6. Aplica ou limita LIMIT para no maximo max_rows.
    """
    if max_rows < 1:
        raise ValueError("max_rows deve ser maior ou igual a 1.")

    if not sql or not sql.strip():
        raise SQLGuardrailError("Consulta SQL vazia.")

    normalized_sensitive = (
        DEFAULT_SENSITIVE_COLUMNS
        if sensitive_columns is None
        else frozenset(col.strip().lower() for col in sensitive_columns if col.strip())
    )

    _validate_single_statement_tokens(sql, dialect=dialect)

    try:
        parsed = sqlglot.parse(sql, read=dialect)
    except ParseError as exc:
        raise SQLGuardrailError(f"Erro de sintaxe SQL: {exc}") from exc

    statements = [stmt for stmt in parsed if stmt is not None]
    if len(statements) != 1:
        raise SQLGuardrailError(
            f"Esperado exatamente 1 statement SQL, encontrado(s): {len(statements)}."
        )

    statement = statements[0]

    if not isinstance(statement, ALLOWED_ROOT_NODES):
        raise SQLGuardrailError(
            f"Apenas consultas SELECT sao permitidas (recebido: {statement.__class__.__name__})."
        )

    _check_forbidden_nodes(statement)
    _check_star_projections(statement)
    _check_sensitive_columns(statement, normalized_sensitive)

    rewritten = _apply_safe_limit(statement, max_rows)
    return rewritten.sql(dialect=dialect)
