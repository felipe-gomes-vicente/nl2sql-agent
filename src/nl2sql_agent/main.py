"""Aplicacao FastAPI expondo /health, /schema e /ask."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import duckdb
from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from nl2sql_agent.agent import NL2SQLAgent, UnanswerableQuestionError
from nl2sql_agent.config import Settings, get_settings
from nl2sql_agent.db import get_schema_summary
from nl2sql_agent.guardrails import SQLGuardrailError
from nl2sql_agent.llm import GeminiSQLGenerator, LLMGenerationError, SQLGenerator
from nl2sql_agent.models import AskRequest, AskResponse

STATIC_DIR = Path(__file__).resolve().parent / "static"

app = FastAPI(
    title="NL2SQL Agent API",
    version="0.1.0",
    description="API REST segura para traducao de perguntas de negocio em SQL read-only.",
)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

SettingsDep = Annotated[Settings, Depends(get_settings)]


def get_llm_generator(settings: SettingsDep) -> SQLGenerator:
    """Instancia o gerador LLM configurado via variaveis de ambiente."""
    try:
        return GeminiSQLGenerator(
            api_key=settings.gemini_api_key,
            model=settings.gemini_model,
            dialect=settings.db_dialect,
            max_rows=settings.max_rows,
            sensitive_columns=settings.sensitive_columns_set,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc


LLMDep = Annotated[SQLGenerator, Depends(get_llm_generator)]


def get_agent(settings: SettingsDep, llm: LLMDep) -> NL2SQLAgent:
    """Instancia o orquestrador NL2SQL com as configuracoes ativas."""
    return NL2SQLAgent(
        db_path=settings.database_path,
        llm=llm,
        max_rows=settings.max_rows,
        max_retries=settings.max_self_correction_retries,
        dialect=settings.db_dialect,
        sensitive_columns=settings.sensitive_columns_set,
    )


AgentDep = Annotated[NL2SQLAgent, Depends(get_agent)]


@app.get("/", include_in_schema=False)
def dashboard() -> FileResponse:
    """Serve o dashboard analitico estatico."""
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/health")
def health(settings: SettingsDep) -> dict[str, object]:
    """Verifica disponibilidade basica da API e do banco local."""
    return {
        "status": "ok",
        "dialect": settings.db_dialect,
        "database_exists": settings.database_path.exists(),
    }


@app.get("/schema")
def schema(settings: SettingsDep) -> dict[str, str]:
    """Retorna o resumo do schema disponivel no banco analitico."""
    try:
        summary = get_schema_summary(settings.database_path)
    except FileNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    return {"schema": summary}


@app.post("/ask", response_model=AskResponse)
def ask(request: AskRequest, agent: AgentDep) -> AskResponse:
    """Traduz uma pergunta de negocio em SQL seguro e retorna tabela estruturada."""
    try:
        return agent.ask(request.question)
    except UnanswerableQuestionError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc
    except SQLGuardrailError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
    except duckdb.Error as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Erro ao executar consulta SQL: {exc}",
        ) from exc
    except LLMGenerationError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc
    except FileNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
