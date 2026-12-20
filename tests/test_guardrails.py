"""Testes unitarios dos guardrails de seguranca AST (sqlglot)."""

from __future__ import annotations

import pytest

from nl2sql_agent.guardrails import SQLGuardrailError, validate_and_rewrite_sql


class TestValidQueries:
    def test_select_adds_default_limit(self) -> None:
        result = validate_and_rewrite_sql(
            "SELECT product_name, unit_price FROM products ORDER BY unit_price DESC",
            max_rows=50,
        )
        assert "LIMIT 50" in result.upper()
        assert result.upper().startswith("SELECT")

    def test_select_preserves_smaller_limit(self) -> None:
        result = validate_and_rewrite_sql(
            "SELECT product_name FROM products LIMIT 10",
            max_rows=100,
        )
        assert "LIMIT 10" in result.upper()

    def test_select_clamps_larger_limit(self) -> None:
        result = validate_and_rewrite_sql(
            "SELECT product_name FROM products LIMIT 5000",
            max_rows=100,
        )
        assert "LIMIT 100" in result.upper()
        assert "5000" not in result

    def test_select_allows_single_trailing_semicolon(self) -> None:
        result = validate_and_rewrite_sql(
            "SELECT order_id, total_amount FROM orders;",
            max_rows=25,
        )
        assert "LIMIT 25" in result.upper()

    def test_select_allows_count_star(self) -> None:
        result = validate_and_rewrite_sql(
            "SELECT status, COUNT(*) AS qtd FROM orders GROUP BY status",
            max_rows=20,
        )
        assert "COUNT(*)" in result.upper()
        assert "LIMIT 20" in result.upper()

    def test_with_cte_select_is_allowed(self) -> None:
        sql = """
        WITH paid_orders AS (
            SELECT customer_id, total_amount
            FROM orders
            WHERE status = 'paid'
        )
        SELECT customer_id, SUM(total_amount) AS revenue
        FROM paid_orders
        GROUP BY customer_id
        ORDER BY revenue DESC
        """
        result = validate_and_rewrite_sql(sql, max_rows=15)
        assert result.upper().startswith("WITH")
        assert "LIMIT 15" in result.upper()

    def test_union_select_is_allowed(self) -> None:
        sql = (
            "SELECT city AS localidade FROM customers "
            "UNION "
            "SELECT state AS localidade FROM customers"
        )
        result = validate_and_rewrite_sql(sql, max_rows=30)
        assert "UNION" in result.upper()
        assert "LIMIT 30" in result.upper()


class TestBlockedQueries:
    @pytest.mark.parametrize("bad_sql", ["", "   ", "\n\t"])
    def test_rejects_empty_sql(self, bad_sql: str) -> None:
        with pytest.raises(SQLGuardrailError, match="vazia"):
            validate_and_rewrite_sql(bad_sql)

    @pytest.mark.parametrize(
        "sql",
        [
            "SELECT order_id FROM orders; DROP TABLE orders",
            "SELECT order_id FROM orders; SELECT customer_id FROM customers",
            "SELECT order_id FROM orders;;",
            "SELECT 1; -- comentario",
        ],
    )
    def test_rejects_multiple_statements(self, sql: str) -> None:
        with pytest.raises(SQLGuardrailError):
            validate_and_rewrite_sql(sql)

    @pytest.mark.parametrize(
        "sql",
        [
            "DROP TABLE customers",
            "DELETE FROM orders WHERE order_id = 1001",
            "UPDATE products SET unit_price = 0",
            "INSERT INTO products (product_id) VALUES (999)",
            "CREATE TABLE evil (id INT)",
            "ALTER TABLE customers ADD COLUMN x INT",
            "TRUNCATE TABLE orders",
            "PRAGMA table_info('customers')",
            "COPY customers TO '/tmp/leak.csv'",
            "ATTACH '/tmp/other.duckdb' AS other",
            "DETACH other",
            "EXPORT DATABASE '/tmp/dump'",
            "GRANT SELECT ON customers TO public",
        ],
    )
    def test_rejects_ddl_dml_and_admin_commands(self, sql: str) -> None:
        with pytest.raises(SQLGuardrailError):
            validate_and_rewrite_sql(sql)

    @pytest.mark.parametrize(
        "sql",
        [
            "SELECT * FROM customers",
            "SELECT c.* FROM customers AS c",
        ],
    )
    def test_rejects_star_projection(self, sql: str) -> None:
        with pytest.raises(SQLGuardrailError, match=r"\*"):
            validate_and_rewrite_sql(sql)

    @pytest.mark.parametrize(
        "sql",
        [
            "SELECT full_name, email FROM customers",
            "SELECT c.CPF AS documento FROM customers c",
            "SELECT full_name FROM customers WHERE telefone IS NOT NULL",
            "SELECT password_hash FROM users",
            "WITH x AS (SELECT customer_id, email AS e FROM customers) SELECT e FROM x",
        ],
    )
    def test_rejects_sensitive_columns(self, sql: str) -> None:
        with pytest.raises(SQLGuardrailError, match="sensivel"):
            validate_and_rewrite_sql(sql)

    def test_rejects_negative_limit(self) -> None:
        with pytest.raises(SQLGuardrailError, match="negativa"):
            validate_and_rewrite_sql("SELECT order_id FROM orders LIMIT -5")

    def test_rejects_non_literal_limit(self) -> None:
        with pytest.raises(SQLGuardrailError, match="literal"):
            validate_and_rewrite_sql("SELECT order_id FROM orders LIMIT 1 + 1")

    def test_rejects_invalid_max_rows(self) -> None:
        with pytest.raises(ValueError, match="max_rows"):
            validate_and_rewrite_sql("SELECT 1", max_rows=0)
