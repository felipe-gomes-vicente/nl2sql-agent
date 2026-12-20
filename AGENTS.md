# AGENTS.md — Especificações, Arquitetura e Regras do Agente NL2SQL

## 1. Objetivo e Escopo do Produto
Construir uma API REST em Python que traduz perguntas de negócio em consultas SQL seguras, executa essas consultas em um banco analítico em modo somente leitura e devolve **resumo executivo + tabela estruturada para dashboards**, junto com a query validada, auditoria de schema e metadados de execução.

O projeto deve demonstrar domínio de engenharia de dados, segurança de consultas e arquitetura de ferramentas de IA — não apenas chamadas diretas a LLM.

## 2. Ambiente, Portabilidade e Stack
- **Ambiente de desenvolvimento:** Linux Mint, Python `3.12.3` em `.venv`, IDE Antigravity (sem dependência de SQL Server ou GPU dedicada).
- **Bancos de dados suportados:**
  - **Padrão local/container:** DuckDB (arquivo analítico em `data/analytics.duckdb`, com opção de execução em container).
  - **Alternativa de servidor em container:** PostgreSQL (via `docker-compose` quando o teste exigir concorrência ou driver externo).
- **Camada de API e validação:** FastAPI, Uvicorn, Pydantic v2, `pydantic-settings`.
- **SQL e AST:** Drivers SQL nativos/read-only + `sqlglot` para validação de AST antes de qualquer leitura.
- **IA / Tool Calling:** `google-genai` (Gemini API via `GEMINI_API_KEY`) com saída estruturada e *tool calling* restrito a consultas de leitura.
- **Observabilidade:** Logs estruturados (JSON) e instrumentação OpenTelemetry (spans de schema, LLM, guardrail, execução SQL e *self-correction*).
- **Qualidade e testes:** `ruff`, `mypy`, `pytest` + `httpx` (com suíte offline via mocks/fixtures).

## 3. Arquitetura e Responsabilidades dos Módulos
Mantenha fronteiras estritas entre camadas (evite acoplamento de SQL dentro de rotas HTTP ou lógica de prompt dentro do driver de banco):

- `src/nl2sql_agent/config.py`: Configurações via `pydantic-settings` (`DATABASE_PATH`, `DB_DIALECT`, `MAX_ROWS`, `QUERY_TIMEOUT_MS`, `MAX_SELF_CORRECTION_RETRIES`, `OTEL_ENABLED`, `SENSITIVE_COLUMNS`).
- `src/nl2sql_agent/schema_audit.py`: Auditoria e introspecção de schema (tabelas, colunas, tipos, chaves/relacionamentos, cardinalidade/estatísticas leves) e **injeção dinâmica de metadados relevantes** para evitar estourar o contexto em bancos grandes.
- `src/nl2sql_agent/db.py`: Conexões read-only (`read_only=True` no DuckDB ou transação/usuário `SELECT`-only no PostgreSQL), limites de tempo/linhas e execução isolada.
- `src/nl2sql_agent/guardrails.py`: Validação de plano/AST via `sqlglot` **antes de qualquer leitura**, bloqueio de comandos destrutivos, bloqueio de colunas sensíveis e reescrita segura de `LIMIT`.
- `src/nl2sql_agent/llm.py`: Abstração (`Protocol`/interface) + adaptador Gemini com *tool calling* restrito a leitura, *few-shot* curto e curado (apenas padrões aprovados), e saída estruturada validada por Pydantic.
- `src/nl2sql_agent/agent.py`: Orquestrador do fluxo (`auditoria de schema` -> `seleção de metadados` -> `geração/tool calling` -> `AST guardrail` -> `execução read-only` -> `self-correction` -> `resumo + tabela`).
- `src/nl2sql_agent/main.py`: Rotas HTTP (`GET /health`, `GET /schema`, `POST /ask`), serialização para dashboards e mapeamento de erros.

## 4. Diferenciais de IA e Engenharia de Contexto
1. **Injeção dinâmica de metadados:** Em vez de despejar o DDL inteiro no prompt, selecione tabelas e colunas relevantes à pergunta (e suas relações diretas) com fallback controlado para o catálogo resumido.
2. **Few-shot restrito:** Use poucos exemplos altamente específicos, fiéis ao dialeto alvo (`duckdb` ou `postgres`), sem exemplos que exponham colunas sensíveis ou funções não permitidas.
3. **Tool calling restrito a `SELECT`/read-only:** Ferramentas expostas ao modelo devem aceitar apenas consultas declarativas de leitura; nunca exponha ferramentas de escrita, DDL ou administração.
4. **Self-correction controlada:** Em erro de sintaxe, coluna inexistente ou violação recuperável de AST, permita no máximo `MAX_SELF_CORRECTION_RETRIES` (padrão `1`), reenviando a query anterior, o erro sanitizado e o trecho de schema correspondente.
5. **Resumo + tabela para dashboards:** A resposta final deve entregar:
   - `summary`: síntese objetiva dos achados (sem inventar números ausentes no resultado).
   - `columns` e `rows`: estrutura tabular pronta para gráficos/tabelas.
   - `sql`, `tables_used`, `row_count`, `truncated`, `attempts`, `latency_ms`.

## 5. Regras de Segurança e Guardrails (Obrigatórias)
Nenhuma consulta gerada por IA pode alcançar o banco sem passar por todas as checagens abaixo:

1. **Single-statement:** Rejeitar múltiplos comandos ou separadores ambíguos que tentem empilhar operações.
2. **Apenas leitura:** Aceitar somente `SELECT` (incluindo CTEs `WITH ... SELECT`). Rejeitar `INSERT`, `UPDATE`, `DELETE`, `MERGE`, `DROP`, `ALTER`, `CREATE`, `TRUNCATE`, `COPY`, `EXPORT`, `IMPORT`, `ATTACH`, `DETACH`, `PRAGMA`, `CALL`, `EXEC` e comandos de transação/permissão.
3. **Bloqueio de colunas sensíveis:** Inspecionar referências de colunas no AST (incluindo aliases e projeções `*` quando o catálogo marcar colunas sensíveis, como `cpf`, `email`, `telefone`, `password_hash`, `token`) e bloquear ou exigir projeção explícita segura.
4. **Limites de execução:** Impor teto de linhas (`LIMIT` automático/clampado em `MAX_ROWS`) e timeout de consulta.
5. **Isolamento de credenciais e logs:** Nunca logar `GEMINI_API_KEY`, strings de conexão com senha ou valores sensíveis de linhas retornadas em traces/logs.

## 6. Observabilidade (Logs Estruturados + OpenTelemetry)
- Emitir logs estruturados em JSON por requisição com `request_id`, `dialect`, `tables_selected`, `attempts`, `row_count`, `guardrail_blocked`, `latency_ms`.
- Instrumentar spans OpenTelemetry nas etapas críticas (`schema.select`, `llm.generate_sql`, `sql.guardrail_validate`, `db.execute_readonly`, `agent.self_correction`), com degradação limpa quando o coletor não estiver ativo.
- Manter métricas de auditoria de schema acessíveis sem vazar dados internos sensíveis.

## 7. Padrões de Código, Testes e Entrega
- **Tipagem:** Type hints completos em funções públicas e compatibilidade com `mypy`.
- **Testes offline primeiro:** Garantir que `pytest` rode sem rede e sem consumo de API externa usando bancos temporários (`tmp_path` / fixtures) e mocks/fakes da camada LLM.
- **Cobertura mínima obrigatória:** AST guardrails (ataques, CTEs, colunas sensíveis, `LIMIT`), auditoria/seleção de schema, *self-correction* (sucesso no retry e esgotamento), contratos da API e comportamento read-only.
- **Reprodutibilidade:** Manter `.env.example`, `Dockerfile` multi-stage, `docker-compose` e CI (`ruff`, `mypy`, `pytest`) alinhados com o `PLAN.md`.
- **Protocolo de trabalho com a IA:** Ao executar uma fase do `PLAN.md`, listar arquivos criados/alterados, explicar trade-offs relevantes e informar os comandos exatos de verificação.