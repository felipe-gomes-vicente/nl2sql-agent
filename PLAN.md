# PLAN.md — Roteiro de Execução para a IA (NL2SQL Agent)

## Instrução para a IA
Leia `AGENTS.md` primeiro. Implemente este projeto em **fases pequenas e verificáveis**. Não pule etapas de segurança nem de testes. Ao terminar cada fase, informe os arquivos criados/alterados e os comandos de verificação (`ruff`, `mypy`, `pytest`).

---

## Fase 0 — Base do Repositório e Configuração
Arquivos a criar:
- `.gitignore`: ignorar `.venv/`, `.env`, `data/*.duckdb`, `__pycache__/`, `.pytest_cache/`, `.mypy_cache/`, `.ruff_cache/`.
- `.env.example`: `GEMINI_API_KEY=`, `GEMINI_MODEL=gemini-2.5-flash`, `DATABASE_PATH=data/analytics.duckdb`, `MAX_ROWS=100`, `MAX_SELF_CORRECTION_RETRIES=1`.
- `pyproject.toml`: dependências de runtime (`fastapi`, `uvicorn`, `pydantic`, `pydantic-settings`, `duckdb`, `sqlglot`, `google-genai`) e dev (`pytest`, `pytest-asyncio`, `httpx`, `ruff`, `mypy`), além da configuração de `ruff`, `mypy` (`strict` ou `disallow_untyped_defs = true`) e `pytest` (`pythonpath = ["src"]`).

Verificação:
- `ruff --version && mypy --version && pytest --version`

---

## Fase 1 — Banco de Dados Local (DuckDB) e Seed
Arquivos a criar:
- `data/seed.sql`: DDL e dados fictícios de vendas/pedidos (`customers`, `products`, `orders`, `order_items`, `payments`). Inclua colunas sensíveis propositalmente (ex.: `email`, `cpf`) para testar bloqueio nos guardrails.
- `scripts/seed_db.py`: script idempotente que recria `data/analytics.duckdb` a partir de `data/seed.sql` e imprime contagem de linhas por tabela.
- `src/nl2sql_agent/config.py`: `Settings` com `pydantic-settings` lendo `.env`.
- `src/nl2sql_agent/db.py`:
  - `get_readonly_connection(db_path: Path)` abrindo DuckDB com `read_only=True`.
  - `get_schema_summary(db_path: Path) -> str` extraindo tabelas, colunas e tipos.
  - `execute_readonly_query(db_path: Path, sql: str, max_rows: int) -> tuple[list[str], list[tuple[Any, ...]]]`.

Verificação:
- `python scripts/seed_db.py`
- `python -c "from pathlib import Path; from nl2sql_agent.db import get_schema_summary; print(get_schema_summary(Path('data/analytics.duckdb')))"`

---

## Fase 2 — Segurança e Guardrails (AST com `sqlglot`)
Arquivos a criar:
- `src/nl2sql_agent/guardrails.py`:
  - Exceção `SQLGuardrailError(ValueError)`.
  - `validate_and_rewrite_sql(sql: str, max_rows: int = 100) -> str`:
    1. Rejeita SQL vazio ou com múltiplos statements (`;`).
    2. Faz parse com `sqlglot.parse(sql, read="duckdb")`.
    3. Exige que o statement raiz seja `SELECT` (incluindo CTEs `WITH ... SELECT`).
    4. Bloqueia nós/comandos perigosos: `Drop`, `Delete`, `Update`, `Insert`, `Create`, `Alter`, `Truncate`, `Command`, `Pragma`, `Copy`, `Attach`, `Detach`.
    5. Bloqueia acesso a colunas sensíveis (`email`, `cpf`, `password_hash`, `telefone`) via inspeção de `exp.Column`.
    6. Aplica/limita `LIMIT` para no máximo `max_rows`.

Verificação:
- `pytest tests/test_guardrails.py`

---

## Fase 3 — Integração com Gemini API (`google-genai`)
Arquivos a criar:
- `src/nl2sql_agent/models.py`:
  - `LLMPlan`: `sql: str`, `explanation: str`, `can_answer: bool`, `reason: str | None = None`.
  - `AskRequest`: `question: str` (`min_length=3`, `max_length=500`).
  - `AskResponse`: `question`, `sql`, `explanation`, `columns`, `rows`, `row_count`, `attempts`, `latency_ms`.
- `src/nl2sql_agent/llm.py`:
  - `SQLGenerator` (`Protocol` / ABC) com `generate_sql(question: str, schema: str, error_feedback: str | None = None) -> LLMPlan`.
  - `GeminiSQLGenerator` usando `google.genai.Client(api_key=...)` e `response_schema=LLMPlan` (ou JSON estruturado validado por Pydantic) com prompt de sistema proibindo DDL/DML e colunas sensíveis.

Verificação:
- `mypy src/nl2sql_agent/models.py src/nl2sql_agent/llm.py`

---

## Fase 4 — Orquestrador com Self-Correction e API FastAPI
Arquivos a criar:
- `src/nl2sql_agent/agent.py`:
  - `NL2SQLAgent`: recebe `db_path`, `llm`, `max_rows`, `max_retries`.
  - Fluxo: obtém schema -> gera SQL -> valida com `guardrails` -> executa no DuckDB.
  - Em erro de sintaxe/execução ou guardrail recuperável (até `max_retries`), reenvia `error_feedback` ao LLM.
  - Registra logs estruturados (`question`, `attempts`, `row_count`, `latency_ms`) sem vazar `GEMINI_API_KEY`.
- `src/nl2sql_agent/main.py`:
  - `GET /health`
  - `GET /schema`
  - `POST /ask` (mapeando erros de segurança/LLM para `400`/`422`/`502` de forma limpa).

Verificação:
- `uvicorn nl2sql_agent.main:app --reload --app-dir src`
- Testar `GET /health`, `GET /schema` e `POST /ask`.

---

## Fase 5 — Camada de Testes (100% Offline com Mocks)
Arquivos a criar:
- `tests/conftest.py`: fixture que cria um banco DuckDB temporário (`tmp_path`) populado com `seed.sql` e um fake/mock de `SQLGenerator`.
- `tests/test_guardrails.py`: cobre `SELECT` válido, `WITH`, injeção de `LIMIT`, bloqueio de `DROP`, `DELETE`, `UPDATE`, `INSERT`, múltiplos statements e acesso a `cpf`/`email`.
- `tests/test_db.py`: cobre conexão `read_only=True`, leitura de schema e recusa de escrita.
- `tests/test_agent.py`: cobre fluxo feliz, `self-correction` em 1 retry após erro SQL e falha após esgotar retries.
- `tests/test_api.py`: cobre `/health`, `/schema` e `/ask` via `httpx.AsyncClient` / `TestClient` com override de dependência (sem chamar a API real do Gemini).

Verificação:
- `pytest -v`
- `ruff check .`
- `mypy src`

---

## Fase 6 — Docker e CI
Arquivos a criar:
- `Dockerfile`: build multi-stage em `python:3.12-slim`, usuário não-root, instala dependências, roda `seed_db.py` no build (ou monta volume) e expõe `uvicorn nl2sql_agent.main:app --host 0.0.0.0 --port 8000`.
- `docker-compose.yml`: sobe o serviço `api` lendo `.env` e persistindo `data/`.
- `.github/workflows/ci.yml`: executa em PR/push: `ruff check .`, `mypy src`, `pytest -v`.

Verificação:
- `docker compose up --build -d` e `curl -s http://localhost:8000/health`