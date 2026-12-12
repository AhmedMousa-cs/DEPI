# NEXUS — Project Intelligence Platform

[![CI](https://github.com/AhmedMousa-cs/DEPI/actions/workflows/ci.yml/badge.svg)](https://github.com/AhmedMousa-cs/DEPI/actions/workflows/ci.yml)

NEXUS turns a project brief and meeting transcripts into an **approved, dated and tracked plan** —
without ever letting an LLM change the plan behind the project manager's back.

> **Agents draft. The PM decides. Every decision is audited.**

---

## Why

Project managers lose days turning scattered documents into a plan, and generic AI assistants
happily invent dates, assign people who are already booked, and "approve" their own work.
NEXUS splits the job:

- **Agents do the drafting** — extraction, stories/tasks, scheduling, review.
- **The PM does the deciding** — every draft is explicitly approved, edited or rejected.
- **Code does the arithmetic** — critical path, capacity, conflicts and delivery health are
  computed deterministically, never guessed by a model.
- **The database is the only writer** — agents propose through validated tools; they never
  write task rows, statuses or dates.

---

## What it does

| # | Stage | Agent | Output | Gate |
|---|-------|-------|--------|------|
| 1 | **Sources** | — | Brief + transcripts stored as text (`.txt`, `.md`, `.docx`, `.pdf`, ≤ 5 MB) | — |
| 2 | **Scope review** | Agent 1 | Requirements grouped by module, with priorities and open questions | PM approves the scope |
| 3 | **Work plan** | Agent 2 | Stories → tasks with estimates, dependencies and assignments | PM decides every draft item |
| 4 | **Schedule** | Agent 3 | CPM dates, critical path, resource conflicts, a versioned plan snapshot | Preview only — the decision happens in Plan review |
| 5 | **Plan review** | Agent 4 | Verdict, risks, findings, confidence, recommendation | PM approves or rejects — the only decision point |
| 6 | **Delivery** | — | Gantt + per-task progress (`todo → in progress → done`) | PM records execution |
| 7 | **Execution updates** | Event interpreter | Progress, blocker and completion posts with category and severity, a project feed, and PM notifications | PM chooses the follow-up; the plan changes only through the gate |
| 8 | **Rebuild** | Agent 3 | Selective re-schedule: locked/published/in-flight windows pinned, blocked or overdue work restarted from today, a successor draft with a real diff | PM approves the draft in Plan review |
| 9 | **Decisions** | — | Four computed trade-off options (absorb, reassign, defer to a milestone, fast-track) with feasibility, impact and affected tasks; applying one enforces its constraints in a rebuild | PM saves & applies → approves the draft |
| 10 | **Changes** | — | Field-level diff, deterministic impact, a staged draft plan | PM accepts a proposal → approves the draft in Plan review |
| 11 | **Portfolio** | — | Cross-project health, resources (role, seniority, skills, capacity), risks, assistant chat | PM only |
| 12 | **Report** | — | PDF status report with Gantt, risks and Arabic shaping | PM only |
| 13 | **Knowledge graph** | GraphRAG | Project-scoped nodes and edges from real foreign keys, plus candidate concepts extracted from notes; cited, bounded retrieval for questions such as "what depends on this task?" | PM reviews candidate edges before they count as verified |

The **Team** tab holds the roster the planner assigns from: name, role title, seniority
(Junior / Mid / Senior / Lead), skills, weekly capacity and availability, with a validated,
all-or-nothing CSV import, a CSV export and Team Leader promotion. The **Portfolio** tab aggregates
that capacity across every active project, so a person who looks fine inside one project can still be
over capacity once their memberships overlap.

Everything is available in **English and Arabic (RTL)**, with a **dark mode**.

---

## Architecture

The browser is a lightweight single-page app. FastAPI handles role-checked requests and persists
business data in PostgreSQL. Long-running agent work is queued as durable jobs and executed by the
worker; the unified LangGraph orchestrator coordinates stages and resumes from PM decisions.

```mermaid
flowchart LR
    subgraph UI[Presentation]
        Browser[Browser]
        SPA[Vanilla JavaScript SPA<br/>app.js · auth.js · CSS<br/>English/Arabic · RTL · dark mode]
        Browser --> SPA
    end

    subgraph API[Application services]
        FastAPI[FastAPI<br/>JWT authentication · role checks · REST API]
        Jobs[Durable job queue<br/>retries · backoff · worker recovery]
        Worker[Python worker]
        Graph[Unified LangGraph orchestrator]
        Agents[Agents 1–4<br/>extract · plan · schedule · review]
        Rules[Deterministic services<br/>dates · capacity · conflicts · health]
        GraphRAG[GraphRAG<br/>project-scoped, cited graph retrieval]
        FastAPI -->|enqueue| Jobs
        Jobs -->|claim and execute| Worker
        Worker --> Graph
        Worker --> GraphRAG
        Graph --> Agents
        Agents --> Rules
        Agents --> GraphRAG
    end

    subgraph Data[Persistence]
        DB[(PostgreSQL 16<br/>SQLAlchemy · Alembic · pgvector)]
        Checkpoints[(Graph checkpoints<br/>resumable project runs)]
        DB --- Checkpoints
    end

    Model[OpenAI-compatible LLM provider]
    Trace[Langfuse tracing]
    SPA -->|Bearer token| FastAPI
    FastAPI <-->|read · validate · persist| DB
    Worker <-->|jobs · project data · audit log| DB
    Graph <-->|checkpoint state| Checkpoints
    Agents <-->|structured calls| Model
    Worker -. telemetry .-> Trace

    classDef ui fill:#e8f1ff,stroke:#3767a8,color:#17233a
    classDef service fill:#e9f7f4,stroke:#16877a,color:#173b38
    classDef data fill:#fff4df,stroke:#c18a24,color:#493817
    classDef external fill:#f3edff,stroke:#7755aa,color:#302345
    class Browser,SPA ui
    class FastAPI,Jobs,Worker,Graph,Agents,Rules,GraphRAG service
    class DB,Checkpoints data
    class Model,Trace external
```

### Orchestration and approval flow

Initial runs begin with extraction. Rebuilds route to the earliest unresolved stale stage. At each
human gate, the durable run waits for the PM; an approved decision resumes the same run. The
published plan remains unchanged until the PM approves the reviewed plan draft.

```mermaid
flowchart TD
    Start([PM starts initial run]) --> Extract[Agent 1 · extract requirements]
    Rebuild([PM requests rebuild]) --> Route[Choose earliest stale stage<br/>extraction · planning · scheduling · risk]
    Route --> Extract
    Route --> Plan[Agent 2 · draft stories and tasks]
    Route --> Schedule[Agent 3 · build schedule]
    Route --> Risk[Agent 4 · review risks]

    Extract --> Changed{Requirements changed<br/>or initial run?}
    Changed -->|Yes| ScopeGate[Scope approval gate]
    Changed -->|No| Plan
    ScopeGate -->|Approve| Plan
    ScopeGate -->|Reject| StopScope([Run ends; PM can revise inputs])
    Plan --> ItemsGate[PM decides draft stories and tasks]
    ItemsGate -->|Decisions complete| Schedule
    Schedule --> Risk
    Risk --> PlanGate[Plan review gate]
    PlanGate -->|Approve| Publish[Publish versioned plan<br/>resolve covered stale markers]
    PlanGate -->|Reject| StopPlan([Keep current plan<br/>leave stale markers open])
    Publish --> Done([Run complete])

    classDef human fill:#fff4df,stroke:#c18a24,color:#493817
    classDef agent fill:#e8f1ff,stroke:#3767a8,color:#17233a
    classDef outcome fill:#e9f7f4,stroke:#16877a,color:#173b38
    class ScopeGate,ItemsGate,PlanGate human
    class Extract,Plan,Schedule,Risk agent
    class Publish,Done,StopScope,StopPlan outcome
```

**Design rules enforced in code**

- A model can only act through **validated tools** with Pydantic schemas; invalid output is
  rejected and retried, never partially applied.
- **Deterministic checks own the facts**: critical path, capacity overload, dependency timing and
  delivery health come from `services/plan_health.py`, `plan_rules.py` and `scheduling.py`.
- **Cross-project capacity is one number**: the resource check sums a person's weekly hours across
  every active project in the overlapping window, so a membership can pass inside each project and
  still exceed 100% in total. The warning names the projects, dates and hours behind it instead of
  silently clipping the load.
- **Evidence caps confidence**: with no tasks, no target date or unassigned work, Agent 4 cannot
  report `high` confidence — the cap reason is stored as a `limitation`.
- **Verdict consistency**: a `blocked` verdict cannot carry an `approve` recommendation.
- **Budgets are enforced server-side** (`LLM_MAX_TOKENS_PER_JOB`, `LLM_DAILY_BUDGET_USD`).
- **Uploaded documents are treated as untrusted input** (`services/injection_guard.py`).
- **Graph facts are derived, not invented**: nodes and edges come from real foreign keys or a
  stored evidence reference and are `verified` by construction. A model can only add a
  `candidate` concept with a quoted source; the PM review endpoint is the only promotion path,
  and any candidate edge lowers GraphRAG confidence to `medium`.
- **Every decision writes an audit row** (`audit_log`): who, what, before/after.
- **One gate for every change**: Agent 3 re-runs, selective rebuilds and applied decisions all emit a
  draft; only Plan review publishes. A rebuild refuses (`409`) while another draft is open.
- **A decision is applied only after its draft exists**: the decision row moves to `applied` after
  the successor version is staged, so a failed rebuild cannot claim success.

---

## Quick start

**Prerequisites:** Docker Desktop (with Compose) and Python 3 (only to serve the static frontend).

```bash
git clone https://github.com/AhmedMousa-cs/DEPI.git
cd DEPI

# 1. Environment
cp .env.example .env          # PowerShell: Copy-Item .env.example .env
#    → set JWT_SECRET to 32+ random characters
#    → set GROQ_API_KEY for the LLM agents (optional: the deterministic path works without it)

# 2. Database + API + worker
docker compose up -d --build

# 3. Seed the demo users
docker compose exec api python -m app.seed

# 4. Frontend (separate terminal)
cd frontend
python -m http.server 5500
```

| URL | What |
|---|---|
| http://localhost:5500 | NEXUS UI |
| http://localhost:8000/docs | OpenAPI / Swagger |
| http://localhost:8000/health | API health check |

### Demo accounts

| Role | Email | Password | Sees |
|---|---|---|---|
| Project Manager | `pm@nexus.test` | `pm12345` | Everything, all projects, all decisions |
| Team Leader | `leader@nexus.test` | `leader12345` | Only assigned projects, read-only (approvals → 403) |

> Containers serve a **built image**. After changing backend code run
> `docker compose up -d --build api worker`.

---

## The plan approval gate

The plan is approved as **one versioned unit**, not task by task:

```
draft ──review──► draft + review ──open gate──► waiting_for_pm ──┬── approve ──► approved (dates written)
                                                                 └── reject  ──► rejected (risks archived)
```

- A **draft** is a full snapshot (tasks, dates, critical path, conflicts, risks).
- The **Schedule** tab is preview-only: Agent 3's draft next to the published Gantt. The legacy
  `POST /projects/{id}/scheduling/{draft_id}/decision` returns `410 Gone`; every decision happens here.
- A **task change** takes the same road: accepting a proposal in Changes stages a draft version
  (the published plan stays live). Approving that draft publishes the edited fields, the recalculated
  dates and the risks in one transaction; rejecting it keeps the current plan. One change draft can
  be open at a time.
- A **selective rebuild** (Decisions → *Structured options* → **Record & apply rebuild**, or the
  internal `/projects/{id}/rebuild` endpoint) re-runs Agent 3 with the
  published windows pinned for locked, completed and in-flight work, restarts blocked or overdue
  not-started work from today, and stages its successor draft. It returns `409` if a draft is
  already waiting, so rebuilds never stack.
- A **decision** (Decisions tab) stages the same kind of draft; the decision is recorded as
  `applied` only once that draft exists. Reviewing and approving it is the same gate.
- A requested start or end date is an **exact working-day constraint** and stays pinned in later
  Agent 3 runs until the PM changes it again.
- Approving writes the snapshot dates to the tasks and moves the project to `active`.
- Rejecting archives the draft and its risks; nothing is written to tasks.
- Approval re-checks the planning inputs inside the transaction (project dates, approved tasks,
  dependencies, capacity and availability). If the warnings shown to the PM have changed, the API
  returns `409 warnings_changed` and the screen refreshes them before the acknowledgement.
- `GET /projects/{id}/plan/versions/{v}/health` is deterministic and PM-only: it explains *why*
  a plan is at risk without spending a single token.

---

## Tests

```bash
# Backend (recommended: same image as production)
make test
# → docker compose run --rm -e RUN_TESTS_IN_DOCKER=1 -v "$PWD/backend:/code" api python -m pytest -q

# Backend on the host (needs a reachable PostgreSQL)
cd backend && python -m pytest -q

# Deterministic golden evals (no API key, no network)
# needs the eval extras once: pip install -r evals/requirements.txt
make eval-check

# Live evals (needs GROQ_API_KEY; free tier is rate-limited)
make eval-agent1
make eval-agent2
make eval-agent2-quality
make eval-agent4
make eval-graphrag          # opt-in GraphRAG grounding judge (skipped without GROQ_API_KEY)
```

Current state: **822 backend tests**, 84 test modules, deterministic golden projects A/B/C, a
DeepEval tool-correctness suite for Agent 4, and graph API/security/performance coverage.

> Run only **one** pytest session at a time — every run rebuilds the shared `nexus_test` database.

CI (`.github/workflows/ci.yml`) runs the backend suite, the deterministic evals and a
`node --check` gate on every push and pull request.

---

## Repository layout

```
backend/
  app/
    api/            FastAPI routers (auth, users, projects, team, sources, scope,
                    planning, scheduling, plan, changes, events, rebuild, decisions,
                    review, orchestrator, supervisor, notifications, portfolio,
                    reports, jobs, graph, knowledge-graph)
    agents/         Agent 1–4 + graph concept extraction + prompts (versioned .md files)
                    + deterministic checks
    services/       jobs queue, plan versions/gate, plan health & rules, delivery,
                    portfolio, changes, rebuild, decisions, event interpreter,
                    knowledge graph builder/query, GraphRAG, PDF reports, injection guard
    tools/          validated LLM tools (compute_dates, capacity, conflicts,
                    graph reads, save_*)
    db/             SQLAlchemy models + session
    schemas/        Pydantic contracts
  alembic/versions/ 23 migrations, single head
  tests/            pytest modules, including graph API, security and performance
frontend/
  index.html        cache-busted app.js / styles.css
  app.js            single-file SPA: views, actions, polling, i18n (EN/AR)
  auth.js           login + token handling
  updates.js        execution updates feed and notifications
  decisions.js      decision options, memory and rebuild diff
  styles.css        light/dark themes, RTL-aware layout
evals/
  golden/           Project A/B/C fixtures + expected metrics
  tests/            deterministic golden + scheduling + Agent 4 tool tests
docs/               handoff, ADRs, plan-approval guide, demo script
demo_data/          brief, transcript and team CSV for the demo project
```

---

## Documentation

| File | Contents |
|---|---|
| [`docs/HANDOFF.md`](docs/HANDOFF.md) | Milestone-by-milestone evidence log (the source of truth) |
| [`docs/decisions.md`](docs/decisions.md) | Architecture Decision Records (ADR-001 → ADR-033) |
| [`docs/plan-approval.md`](docs/plan-approval.md) | How the approval gate and Agent 4 work |
| [`docs/demo-script.md`](docs/demo-script.md) | End-to-end demo script: pipeline, gate, updates, rebuild, decisions |
| [`docs/project-a-brief.md`](docs/project-a-brief.md) | Demo brief used by the script |

---

## Known limitations / next phase

Honest list, so nobody is surprised in a demo:

- **There is no autonomous Agent 5.** Portfolio supervision is a deterministic rule layer
  (`app/supervisor/rules.py`) with PM-only dispositions; the model only phrases each alert. Nothing
  above the portfolio can reassign people or edit a plan on its own.
- **Rebuilds are PM-triggered.** An execution update or a stale draft does not invalidate or
  rebuild a plan automatically; the PM decides. Applying a decision is the one action that triggers
  its own rebuild.
- **Progress updates and notifications use polling**, not push (no WebSocket/SSE), and
  notifications are **in-app only** (no email or chat integration).
- **Four fixed option types** (absorb, reassign, defer, fast-track); there is no free-form
  what-if simulator.
- **No undo or reopen.** A published plan is corrected with a new change draft, never rewound.
- **The live Agent 4 eval needs a paid LLM tier** (~40k tokens per review). The
  *Automatic checks only* button runs the same deterministic checks with no model call, so a
  demo never depends on the rate limit.
- **No frontend test suite**; CI only syntax-checks the frontend JavaScript.
- **GraphRAG is keyword + traversal, not embeddings.** Node search is deterministic term matching
  and concept deduplication uses exact canonical keys, so paraphrases do not merge in v1.
  Candidate concept extraction is best-effort per source and remains unverified until PM review.

---

## Contributing

- `main` is protected: all changes go through a Pull Request.
- Branch names describe the work (`feature/…`, `fix/…`).
- Definition of Done: tests pass, UI is wired end to end, `.env.example` is up to date, and the
  migration chain still has **one head**.

## try it now : https://nexus-depi-production.up.railway.app/
