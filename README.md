# AI2BI — Conversational BI Engine

AI2BI is a conversational analytics application that converts natural-language business questions into validated read-only PostgreSQL queries.

It combines LangGraph-based workflow orchestration, KPI-aware schema retrieval using ChromaDB, least-privilege PostgreSQL query execution, Redis-backed conversation memory, and a Next.js + Recharts frontend.

The project is intended as a portfolio demonstration of NL2SQL, agent orchestration, RAG, and safe AI-to-database integration.

---

## Architecture

```text
Frontend (Next.js + Recharts)
        │
        ▼
FastAPI (/api/v1/chat, /api/v1/kpis, /api/v1/sessions)
        │
        ▼
LangGraph Engine
  load_memory -> supervisor -> kpi_clarifier -> schema_retriever
  -> coding_agent -> sql_validator -> [repair_agent] -> sql_executor
  -> result_formatter -> save_memory
        │
        ├── PostgreSQL 18 (analytics schema + ai2bi_reader role)
        ├── ChromaDB 1.5.9 (schema + KPI embeddings, local ONNX)
        └── Redis 8.12 (user/session memory + query recall cache)
```

---

## Zero-Cost ($0) LLM & Embedding Design

AI2BI avoids paid API lock-in via a provider abstraction (`app/llm/`):

- **Primary / Cloud Free Tier (`OpenAICompatibleProvider`)**: Works with **Groq free tier** (`llama-3.3-70b-versatile`), **Google Gemini API free tier**, or **OpenRouter** free endpoints via `LLM_BASE_URL` and `LLM_API_KEY`.
- **Offline Local Fallback (`LocalLLMProvider`)**: Uses local **Ollama** (`/api/chat` with JSON Schema `format` enforcement, e.g., `qwen2.5-coder:3b`), selected automatically when no API key is set or when the primary fails.
- **Embeddings ($0 Local)**: Uses ChromaDB's built-in local ONNX embeddings (`all-MiniLM-L6-v2`) or local Ollama (`nomic-embed-text`).

---

## RetailPulse Dataset & Governed KPIs

- **10 relational tables** in schema `analytics`: `regions`, `categories`, `suppliers`, `customers` (plus `customers_safe` view), `products`, `orders`, `order_items`, `payments`, `returns`, `inventory_snapshots`.
- **Deterministic seeding** (`database/seed/generate_data.py`, seed `42`): ~285k+ rows at `--scale 1.0` with Q4 Electronics seasonality, repeat buyers, high-return regions, and low-margin categories.
- **22 governed KPIs** in `data/kpis.yaml` with explicit SQL formulas, synonyms, required tables, and ambiguity groups (`gross_revenue` vs `net_revenue`, `customer_churn_30d` vs `customer_churn_90d`).

---

## Quickstart (Windows / Docker)

1. **Create environment file:**
   ```powershell
   copy .env.example .env
   ```
2. **Start PostgreSQL, Redis, and ChromaDB:**
   ```powershell
   docker compose up -d postgres redis chroma
   ```
3. **Create Python 3.12 virtual environment and install dependencies:**
   ```powershell
   py -3.12 -m venv .venv
   .\.venv\Scripts\activate
   pip install -r requirements.txt
   ```
4. **Seed RetailPulse & index ChromaDB:**
   ```powershell
   python -m scripts.seed_database --scale 1.0
   python -m scripts.index_schema
   ```
5. **Run FastAPI backend:**
   ```powershell
   uvicorn app.main:app --reload --port 8000
   ```
6. **Run Next.js frontend:**
   ```powershell
   cd frontend
   copy .env.local.example .env.local
   npm install
   npm run dev
   ```

---

## Security Model (Defense in Depth)

1. **Prompt-injection pre-checks** in `SupervisorAgent`.
2. **Structured Pydantic JSON outputs** for routing, clarification, and SQL generation.
3. **SQLGlot AST validation** (`app/sql/validator.py`): single `SELECT`/`WITH`/`UNION` statement only; rejects DDL/DML/COPY/LOCK/`SELECT INTO`, blocked functions (`pg_sleep`, `pg_read_file`), system catalogs (`pg_catalog`, `information_schema`), and unapproved tables; injects/clamps `LIMIT 500`.
4. **Least-privilege PostgreSQL role** (`ai2bi_reader` in `database/roles.sql`) with `SELECT` only on `analytics`, `default_transaction_read_only = on`, and `statement_timeout = 5s`.
5. **User/session-isolated Redis keys** (`ai2bi:user:{user_id}:session:{session_id}:messages`) and log secret redaction.

---

## Verification & Evaluation

Run linting, type checks, tests, and offline evaluation:

```powershell
ruff check .
mypy app database scripts
pytest tests/unit tests/security tests/evaluation tests/integration -v
python -m scripts.evaluate
```

---

## Limitations & Scope

- Single retail domain (`RetailPulse`); arbitrary external database onboarding, DDL generation, DML mutations, and enterprise SSO/RBAC are explicitly out of MVP scope.
- Automated unit, security, integration, and retrieval-eval tests run with mocked/scripted LLM responses so CI remains deterministic and $0; live end-to-end SQL execution accuracy depends on running PostgreSQL + a configured LLM endpoint and should be measured directly on your target model before quoting benchmark numbers.
