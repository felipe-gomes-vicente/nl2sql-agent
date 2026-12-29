# NL2SQL Agent

**Language:** **Português (Brasil)** | [English](README.md)

API REST em Python e dashboard visual interativo que traduz perguntas de negócio em linguagem natural para consultas SQL **seguras e somente leitura** sobre um banco analítico DuckDB, retornando resumo executivo, métricas de execução, tabela estruturada e SQL auditável.

O foco do projeto vai além de chamar uma LLM diretamente: aplica **validação de AST (`sqlglot`) antes de qualquer leitura**, acesso **read-only no driver**, **bloqueio de colunas sensíveis**, **self-correction limitada**, **observabilidade estruturada (JSON + OpenTelemetry)** e **suíte de testes 100% offline**.

---

## Demonstração

![NL2SQL Agent Demo](demo/nl2sql_demo.gif)

Assista à demonstração completa narrada (`1280×720`, H.264 + AAC):
- **[Vídeo em Português (BR)](demo/nl2sql_demo_pt-BR.mp4)**
- **[Vídeo em Inglês](demo/nl2sql_demo_en.mp4)**

---

## Principais Funcionalidades

- **NL2SQL com saída estruturada:** usa Gemini API (`google-genai`) com `response_schema=LLMPlan` validado via Pydantic v2.
- **Guardrails de segurança via AST (`sqlglot`):** bloqueia múltiplos statements, DDL/DML/comandos administrativos, projeções `*` e colunas sensíveis, além de aplicar/limitar `LIMIT`.
- **Banco analítico somente leitura:** conexões DuckDB abertas com `read_only=True` e teto de linhas via `fetchmany(max_rows)`.
- **Self-correction controlada:** em erro de execução DuckDB ou violação recuperável de guardrail, reenvia o erro sanitizado ao modelo até `MAX_SELF_CORRECTION_RETRIES` vezes.
- **Dashboard visual integrado (`GET /`):** HTML/CSS/JS puro servido pelo próprio FastAPI (sem etapa de build frontend), com gráficos automáticos em SVG (colunas verticais e barras horizontais), tabela filtrável, exportação CSV, cópia do SQL, histórico da sessão (`localStorage`) e explorador de schema com destaque para colunas bloqueadas.
- **Observabilidade:** logs estruturados em JSON por requisição e spans OpenTelemetry (`schema.select`, `llm.generate_sql`, `sql.guardrail_validate`, `db.execute_readonly`, `agent.self_correction`).
- **Docker e CI:** imagem multi-stage com usuário não-root, `docker-compose.yml` e workflow de CI no GitHub Actions.

---

## Stack e Ferramentas

| Camada | Tecnologias |
| --- | --- |
| Linguagem & Runtime | Python `>= 3.12` |
| API & Validação | FastAPI, Uvicorn, Pydantic v2, `pydantic-settings` |
| Banco Analítico | DuckDB (`read_only=True`) |
| Segurança SQL / AST | `sqlglot` |
| IA / LLM | `google-genai` (Gemini API, saída estruturada) |
| Observabilidade | Logs estruturados em JSON + `opentelemetry-api` |
| Frontend / Dashboard | HTML5, CSS3, JavaScript ES6+ e SVG puro (100% offline) |
| Testes & Qualidade | `pytest`, `pytest-asyncio`, `httpx`, `ruff`, `mypy` (`strict = true`) |
| Empacotamento & CI | `pyproject.toml` (setuptools), Docker (multi-stage), Docker Compose, GitHub Actions |

---

## Arquitetura

```mermaid
flowchart LR
    U[Usuário / Dashboard] --> API[FastAPI: main.py]
    API --> AG[NL2SQLAgent: agent.py]
    AG --> DB_S[db.py: get_schema_summary]
    AG --> LLM[llm.py: GeminiSQLGenerator]
    LLM --> AG
    AG --> GR[guardrails.py: validate_and_rewrite_sql]
    GR -->|Violação ou erro SQL| SC{Retry <= max_retries?}
    SC -->|Sim| LLM
    SC -->|Não| ERR[HTTP 400 / 422 / 502]
    GR -->|SQL seguro + LIMIT| DB_Q[db.py: execute_readonly_query]
    DB_Q --> DUCK[(DuckDB read_only=True)]
    DB_Q --> RES[AskResponse: summary, SQL, tabela, KPIs]
    RES --> U
```

### Estrutura de Diretórios

```text
nl2sql-agent/
├── data/
│   ├── seed.sql                    # DDL e dados fictícios (inclui colunas sensíveis)
│   └── analytics.duckdb            # Gerado por scripts/seed_db.py (ignorado no Git)
├── scripts/
│   └── seed_db.py                  # Recriação idempotente do DuckDB local
├── src/nl2sql_agent/
│   ├── config.py                   # Configurações via pydantic-settings (.env)
│   ├── db.py                       # Conexão read-only, resumo de schema e execução
│   ├── guardrails.py               # Validação AST (sqlglot) e reescrita de LIMIT
│   ├── models.py                   # Modelos Pydantic: LLMPlan, AskRequest, AskResponse
│   ├── llm.py                      # Protocol SQLGenerator + GeminiSQLGenerator
│   ├── agent.py                    # Orquestrador, self-correction, logs e spans OTEL
│   ├── main.py                     # Rotas FastAPI (/, /health, /schema, /ask)
│   └── static/
│       ├── index.html              # Estrutura do dashboard
│       ├── styles.css              # Tema escuro responsivo
│       └── app.js                  # Lógica, gráficos SVG, tabela, CSV e schema drawer
├── tests/
│   ├── conftest.py                 # Banco DuckDB temporário e FakeSQLGenerator
│   ├── test_db.py                  # Testes da camada read-only
│   ├── test_guardrails.py          # Testes de AST, ataques, PII e LIMIT
│   ├── test_agent.py               # Testes do fluxo e self-correction
│   └── test_api.py                 # Testes HTTP assíncronos (httpx) e dashboard
├── .github/workflows/ci.yml        # Pipeline CI (ruff, mypy, pytest)
├── Dockerfile                      # Build multi-stage com usuário não-root
├── docker-compose.yml              # Serviço api na porta 8000
├── pyproject.toml                  # Dependências e configs de ruff, mypy e pytest
├── .env.example                    # Modelo de variáveis de ambiente
├── AGENTS.md                       # Especificações e regras de arquitetura/segurança
└── PLAN.md                         # Roteiro incremental de implementação
```

---

## Guardrails de Segurança

Nenhuma consulta gerada pela IA chega ao DuckDB sem passar por todas as camadas de proteção em `src/nl2sql_agent/guardrails.py` e `src/nl2sql_agent/db.py`:

1. **Statement único:** rejeita SQL vazio, múltiplos comandos e `;` fora do final (via tokenização com `sqlglot`).
2. **Apenas leitura na AST:** aceita somente `SELECT` (incluindo CTEs `WITH ... SELECT`) e operações de conjunto (`UNION`, `INTERSECT`, `EXCEPT`).
3. **Bloqueio de comandos perigosos em toda a árvore:** rejeita `Drop`, `Delete`, `Update`, `Insert`, `Merge`, `Create`, `Alter`, `TruncateTable`, `Command`, `Pragma`, `Copy`, `Attach`, `Detach`, `Export`, `Transaction`, `Commit`, `Rollback`, `Grant`, `Revoke`, `Set`, `Use` e `LoadData`.
4. **Proteção de dados sensíveis (PII):**
   - Bloqueia referências a colunas sensíveis (`email`, `cpf`, `telefone`, `password_hash`, `token` por padrão, configurável via `SENSITIVE_COLUMNS`), mesmo com alias, maiúsculas/minúsculas ou dentro de CTEs.
   - Bloqueia projeções `*` e `alias.*` (preservando `COUNT(*)`), exigindo colunas explícitas.
5. **Limites de execução:**
   - Aplica `LIMIT MAX_ROWS` quando ausente.
   - Reduz (`clamp`) `LIMIT` maior que `MAX_ROWS`.
   - Rejeita `LIMIT` negativo ou não literal.
   - Driver DuckDB reforça o teto com `fetchmany(max_rows)` em conexão `read_only=True`.
6. **Isolamento de credenciais e logs:** `GEMINI_API_KEY` e valores das linhas retornadas nunca são logados. Erros da SDK `google-genai` expõem apenas o tipo da exceção, código HTTP e status.

---

## Banco de Dados Analítico e SQL (DuckDB)

O script `data/seed.sql` popula 5 tabelas fictícias de vendas/pedidos:

| Tabela | Linhas | Principais colunas |
| --- | ---: | --- |
| `customers` | 10 | `customer_id`, `full_name`, `city`, `state`, `segment`, `created_at` + **sensíveis:** `email`, `cpf`, `telefone` |
| `products` | 8 | `product_id`, `sku`, `product_name`, `category`, `unit_price`, `cost_price`, `active` |
| `orders` | 12 | `order_id`, `customer_id`, `order_date`, `status`, `sales_channel`, `shipping_fee`, `total_amount` |
| `order_items` | 22 | `order_item_id`, `order_id`, `product_id`, `quantity`, `unit_price`, `discount_amount` |
| `payments` | 12 | `payment_id`, `order_id`, `payment_method`, `payment_status`, `paid_amount`, `paid_at` |

### Recriar o banco local (idempotente)

```bash
.venv/bin/python scripts/seed_db.py
```

### Inspecionar o schema ou rodar uma consulta read-only via Python

```bash
PYTHONPATH=src .venv/bin/python -c "from pathlib import Path; from nl2sql_agent.db import get_schema_summary; print(get_schema_summary(Path('data/analytics.duckdb')))"
```

---

## Endpoints da API

| Método | Rota | Descrição |
| --- | --- | --- |
| `GET` | `/` | Dashboard visual interativo (HTML/CSS/JS) |
| `GET` | `/health` | Status da API, dialeto configurado e existência do banco |
| `GET` | `/schema` | Resumo das tabelas, colunas e tipos do schema `main` |
| `POST` | `/ask` | Recebe pergunta de negócio, valida/executa SQL e retorna resumo + tabela |
| `GET` | `/docs` | Documentação interativa OpenAPI (Swagger UI) |

### Exemplo de `POST /ask`

Requisição:

```bash
curl -s -X POST http://localhost:8000/ask \
  -H "Content-Type: application/json" \
  -d '{"question": "Quantos pedidos existem por status?"}'
```

Resposta (`200 OK`):

```json
{
  "question": "Quantos pedidos existem por status?",
  "sql": "SELECT status, COUNT(*) AS qtd FROM orders GROUP BY status ORDER BY status LIMIT 100",
  "explanation": "Conta pedidos agrupados por status.",
  "columns": ["status", "qtd"],
  "rows": [
    ["cancelled", 1],
    ["paid", 9],
    ["pending", 1],
    ["refunded", 1]
  ],
  "row_count": 4,
  "truncated": false,
  "tables_used": ["orders"],
  "attempts": 1,
  "latency_ms": 216.8
}
```

### Mapeamento de erros

| Status HTTP | Causa |
| --- | --- |
| `400 Bad Request` | Bloqueio de segurança (`SQLGuardrailError`) ou erro SQL após esgotar retries |
| `422 Unprocessable Content` | Pergunta fora do schema / exige dados sensíveis (`can_answer=false`) ou falha de validação Pydantic (`question` fora de `3..500` caracteres) |
| `502 Bad Gateway` | Falha ao comunicar com a API Gemini ou resposta fora do schema `LLMPlan` |
| `503 Service Unavailable` | `GEMINI_API_KEY` não configurada ou arquivo DuckDB ausente |

---

## Configuração (`.env`)

Copie `.env.example` para `.env`:

```bash
cp .env.example .env
```

Variáveis suportadas (`src/nl2sql_agent/config.py`):

| Variável | Padrão | Descrição |
| --- | --- | --- |
| `GEMINI_API_KEY` | `""` | Chave da Gemini API (gerada no Google AI Studio) |
| `GEMINI_MODEL` | `gemini-2.5-flash` | Modelo Gemini utilizado (verifique disponibilidade para sua conta) |
| `DATABASE_PATH` | `data/analytics.duckdb` | Caminho do arquivo DuckDB |
| `DB_DIALECT` | `duckdb` | Dialeto SQL usado no parse e prompts |
| `MAX_ROWS` | `100` | Limite máximo de linhas retornadas (`1..10000`) |
| `QUERY_TIMEOUT_MS` | `5000` | Configuração de timeout de consulta (`100..60000`) |
| `MAX_SELF_CORRECTION_RETRIES` | `1` | Máximo de tentativas extras de correção (`0..5`) |
| `OTEL_ENABLED` | `false` | Flag de observabilidade OpenTelemetry |
| `SENSITIVE_COLUMNS` | `email,cpf,telefone,password_hash,token` | Lista CSV de colunas bloqueadas |

> O arquivo `.env` está no `.gitignore`. Nunca versione chaves reais.

---

## Execução Local

```bash
# 1. Criar/ativar ambiente virtual e instalar dependências
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"

# 2. Gerar banco DuckDB local
python scripts/seed_db.py

# 3. Configurar variáveis de ambiente
cp .env.example .env
# Preencha GEMINI_API_KEY (e ajuste GEMINI_MODEL se necessário) no .env

# 4. Subir a API + Dashboard
uvicorn nl2sql_agent.main:app --reload --app-dir src
```

Acesse:
- **Dashboard:** `http://localhost:8000/`
- **Swagger UI:** `http://localhost:8000/docs`

---

## Execução com Docker

```bash
# Subir o container (build multi-stage, usuário não-root)
docker compose up --build -d

# Verificar saúde e schema
curl -s http://localhost:8000/health
curl -s http://localhost:8000/schema

# Logs e encerramento
docker compose logs -f api
docker compose down
```

> Observação: o `docker-compose.yml` monta `./data:/app/data`. Mantenha `data/analytics.duckdb` gerado localmente com `python scripts/seed_db.py` para que o volume não oculte o banco gerado no build da imagem.

---

## Testes, Lint e Tipagem

Toda a suíte de testes roda **100% offline**, usando bancos DuckDB temporários (`tmp_path`) e `FakeSQLGenerator` (sem consumir a API do Gemini).

```bash
# Suíte completa de testes
.venv/bin/pytest -v

# Testes por módulo
.venv/bin/pytest tests/test_guardrails.py -v
.venv/bin/pytest tests/test_db.py -v
.venv/bin/pytest tests/test_agent.py -v
.venv/bin/pytest tests/test_api.py -v

# Lint (Ruff)
.venv/bin/ruff check .

# Checagem estrita de tipos (MyPy)
.venv/bin/mypy src scripts tests

# Validação de sintaxe do JS do dashboard (opcional)
node --check src/nl2sql_agent/static/app.js
```

O workflow [.github/workflows/ci.yml](file:///home/felipe/Documentos/www/nl2sql-agent/.github/workflows/ci.yml) executa automaticamente `ruff check .`, `mypy src scripts tests` e `pytest -v` em push/PR para `main` e `master`.
