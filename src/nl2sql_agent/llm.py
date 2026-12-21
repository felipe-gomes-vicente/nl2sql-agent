"""Abstracao de geracao NL2SQL e adaptador Gemini (google-genai)."""

from __future__ import annotations

from typing import Protocol

from google import genai
from google.genai import types
from google.genai.errors import APIError
from pydantic import ValidationError

from nl2sql_agent.guardrails import DEFAULT_SENSITIVE_COLUMNS
from nl2sql_agent.models import LLMPlan

_FEW_SHOT_EXAMPLES = """
Exemplos aprovados (dialeto DuckDB):
Pergunta: Qual o faturamento total por categoria de produto em pedidos pagos?
SQL:
SELECT p.category, SUM(oi.quantity * oi.unit_price - oi.discount_amount) AS revenue
FROM order_items oi
JOIN orders o ON o.order_id = oi.order_id
JOIN products p ON p.product_id = oi.product_id
WHERE o.status = 'paid'
GROUP BY p.category
ORDER BY revenue DESC

Pergunta: Quantos pedidos existem por status?
SQL: SELECT status, COUNT(*) AS order_count FROM orders GROUP BY status ORDER BY order_count DESC
""".strip()


class LLMGenerationError(RuntimeError):
    """Erro ao gerar ou validar a resposta estruturada do provedor de LLM."""


class SQLGenerator(Protocol):
    """Interface de geracao de plano SQL a partir de linguagem natural."""

    def generate_sql(
        self,
        question: str,
        schema: str,
        error_feedback: str | None = None,
    ) -> LLMPlan:
        """Gera um LLMPlan seguro para a pergunta informada."""
        ...


def build_system_instruction(
    dialect: str = "duckdb",
    max_rows: int = 100,
    sensitive_columns: frozenset[str] = DEFAULT_SENSITIVE_COLUMNS,
) -> str:
    """Constroi a instrucao de sistema com regras de seguranca e few-shot curado."""
    blocked_cols = ", ".join(sorted(sensitive_columns))
    return (
        f"Voce e um engenheiro de dados especialista em SQL ({dialect}). "
        "Sua tarefa e traduzir perguntas de negocio em UMA unica consulta SQL de leitura.\n\n"
        "Regras obrigatorias:\n"
        "1. Gere apenas SELECT (incluindo CTEs WITH ... SELECT). Nunca gere INSERT, UPDATE, "
        "DELETE, MERGE, DROP, ALTER, CREATE, TRUNCATE, PRAGMA, COPY, ATTACH, DETACH ou EXPORT.\n"
        "2. Nunca use multiplos statements nem ';'.\n"
        "3. Nunca use SELECT * ou alias.*. Liste sempre as colunas explicitamente "
        "(COUNT(*) e permitido).\n"
        f"4. Nunca acesse colunas sensiveis ({blocked_cols}). Se a pergunta exigir dados "
        "sensiveis ou nao puder ser respondida com o schema disponivel, retorne "
        "can_answer=false, sql='' e explique em reason.\n"
        f"5. Respeite o limite maximo de {max_rows} linhas quando apropriado.\n"
        "6. Responda em portugues nos campos explanation e reason.\n\n"
        f"{_FEW_SHOT_EXAMPLES}"
    )


def build_user_prompt(
    question: str,
    schema: str,
    error_feedback: str | None = None,
) -> str:
    """Monta o prompt de usuario com schema e eventual feedback de erro para retry."""
    parts = [
        "Schema disponivel:",
        schema,
        "",
        f"Pergunta do usuario: {question}",
    ]
    if error_feedback:
        parts.extend(
            [
                "",
                "A tentativa anterior falhou com o seguinte erro:",
                error_feedback,
                "Corrija a consulta respeitando o schema e todas as regras de seguranca.",
            ]
        )
    return "\n".join(parts)


class GeminiSQLGenerator:
    """Adaptador Gemini usando google-genai com saida estruturada (LLMPlan)."""

    def __init__(
        self,
        api_key: str,
        model: str = "gemini-2.5-flash",
        dialect: str = "duckdb",
        max_rows: int = 100,
        sensitive_columns: frozenset[str] = DEFAULT_SENSITIVE_COLUMNS,
    ) -> None:
        if not api_key or not api_key.strip():
            raise ValueError("GEMINI_API_KEY nao configurada.")

        self._model = model
        self._dialect = dialect
        self._max_rows = max_rows
        self._sensitive_columns = sensitive_columns
        self._client = genai.Client(api_key=api_key)

    def generate_sql(
        self,
        question: str,
        schema: str,
        error_feedback: str | None = None,
    ) -> LLMPlan:
        """Invoca a API Gemini e retorna um LLMPlan validado por Pydantic."""
        config = types.GenerateContentConfig(
            system_instruction=build_system_instruction(
                dialect=self._dialect,
                max_rows=self._max_rows,
                sensitive_columns=self._sensitive_columns,
            ),
            temperature=0.0,
            response_mime_type="application/json",
            response_schema=LLMPlan,
        )
        prompt = build_user_prompt(
            question=question,
            schema=schema,
            error_feedback=error_feedback,
        )

        try:
            response = self._client.models.generate_content(
                model=self._model,
                contents=prompt,
                config=config,
            )
        except APIError as exc:
            code = getattr(exc, "code", None)
            api_status = getattr(exc, "status", None)
            detail_parts = [p for p in (str(code) if code else "", api_status or "") if p]
            suffix = f" [{' '.join(detail_parts)}]" if detail_parts else ""
            raise LLMGenerationError(
                f"Falha ao chamar a API Gemini ({exc.__class__.__name__}){suffix}."
            ) from exc
        except Exception as exc:
            raise LLMGenerationError(
                f"Falha ao chamar a API Gemini ({exc.__class__.__name__})."
            ) from exc

        parsed = response.parsed
        if isinstance(parsed, LLMPlan):
            return parsed

        text = response.text
        if not text:
            raise LLMGenerationError("A API Gemini retornou uma resposta vazia.")

        try:
            return LLMPlan.model_validate_json(text)
        except ValidationError as exc:
            raise LLMGenerationError(
                "A resposta da API Gemini nao seguiu o schema LLMPlan esperado."
            ) from exc
