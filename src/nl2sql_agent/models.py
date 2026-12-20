"""Modelos Pydantic para planejamento LLM e contratos da API REST."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class LLMPlan(BaseModel):
    """Plano estruturado retornado pelo gerador NL2SQL."""

    sql: str = Field(
        default="",
        description="Consulta SQL read-only (SELECT ou WITH ... SELECT) sem ';'.",
    )
    explanation: str = Field(
        ...,
        description="Explicacao curta em portugues do que a consulta responde.",
    )
    can_answer: bool = Field(
        ...,
        description="Indica se a pergunta pode ser respondida com o schema seguro disponivel.",
    )
    reason: str | None = Field(
        default=None,
        description="Motivo quando can_answer for false (ex.: coluna sensivel ou fora do schema).",
    )


class AskRequest(BaseModel):
    """Corpo da requisicao para POST /ask."""

    question: str = Field(..., min_length=3, max_length=500)


class AskResponse(BaseModel):
    """Resposta estruturada pronta para consumo por dashboards e clientes."""

    question: str
    sql: str
    explanation: str
    columns: list[str]
    rows: list[list[Any]]
    row_count: int
    truncated: bool = False
    tables_used: list[str] = Field(default_factory=list)
    attempts: int
    latency_ms: float
