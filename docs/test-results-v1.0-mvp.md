# NEXUS v1.0-mvp Test & Verification Results

**Date:** 2026-12-07  
**Branch:** `feat/knowledge-graph-retrieval-engine` (merged with `origin/main` at `ffca21d`)

---

## 1. Docker Compose Stack

Services defined in `docker-compose.yml` (`docker compose config --services`):
- `db` (`pgvector/pgvector:pg16`, port `5432`) — `Up (healthy)`
- `api` (`depi-api`, port `8000`) — `Up (healthy)`
- `worker` (`depi-worker`) — `Up (healthy)`
- `frontend` (`nginx:alpine`, port `8080`, serving `./frontend`) — `Up (healthy)`

`http://localhost:8080` serves the SPA with HTTP `200` and CORS enabled for `http://localhost:8080` and `http://127.0.0.1:8080` in `backend/app/main.py`.

---

## 2. Database Migrations & Seed

- `docker compose exec -T api printenv DATABASE_URL`:
  `postgresql+psycopg://nexus:change-me@db:5432/nexus`
- `docker compose exec -T api alembic heads`:
  `b7d1e4f2a6c9 (head)` (single Alembic head)
- `docker compose exec -T api alembic history --indicate-current`:
  `a9c4e2f7b1d3 -> b7d1e4f2a6c9 (head) (current), knowledge graph tables`

---

## 3. Automated Test Suites

| Suite | Command | Result | Notes |
|---|---|---|---|
| Backend full suite | `docker compose run --rm -e RUN_TESTS_IN_DOCKER=1 api python -m pytest -q` | **804 passed**, 2 warnings (`11m 30s`) | Includes API, auth, security, performance (`EXPLAIN`), orchestrator, supervisor, and deterministic GraphRAG grounding tests |
| Evals deterministic suite | `PYTHONPATH=backend python -m pytest evals/tests -q` | **56 passed** (`6.43s`) | Golden projects A/B/C, scheduling pipeline, Agent 1/4 tool correctness |
| DeepEval GraphRAG grounding | `evals/test_deepeval_graphrag_grounding.py` | **Skipped** (requires `GROQ_API_KEY`) | `.env` currently has `GROQ_API_KEY` empty; opt-in LLM-as-judge check runs when `GROQ_API_KEY` is configured |

---

## 4. API Documentation & OpenAPI Snapshot

- [`docs/openapi-snapshot.json`](./openapi-snapshot.json) regenerated from `http://localhost:8000/openapi.json` (includes all 8 `/projects/{project_id}/knowledge-graph/*` endpoints).
- [`docs/API.md`](./API.md) created with base URLs, JWT auth flow, and `curl` examples.

---

## 5. Observability / Langfuse Wiring

- `backend/app/db/models.py:286`: `trace_id: Mapped[str | None] = mapped_column(String(64), nullable=True)` on `AgentRun`.
- `backend/app/llm/runner.py`: `get_tracer()` records `trace_id` per structured LLM run (`SELECT count(*), count(trace_id) FROM agent_runs;` -> `5` total runs, `3` with `trace_id`).
- **Pending external verification:** `LANGFUSE_PUBLIC_KEY` and `LANGFUSE_SECRET_KEY` are empty in `.env`, so live Langfuse dashboard trace ingestion and `make eval-graphrag` should be run once API keys are populated, along with the clean-clone test on a second machine/VM.
