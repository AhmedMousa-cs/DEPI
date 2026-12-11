# NEXUS: Architecture Decisions

Date: 2026-10-30 | Team: NEXUS (DEPI)

These decisions are agreed upon and must not be changed without a documented reason.

| Topic | Decision | Notes |
|---|---|---|
| Backend | Python 3.11+ | Containers run 3.11 |
| API | FastAPI + Uvicorn | |
| Database | PostgreSQL with pgvector | Required for PostgresSaver, pgvector, Docker |
| ORM and migrations | SQLAlchemy 2 + Alembic | One linear chain (ADR-003) |
| Validation | Pydantic v2 | Agent outputs must conform to schemas |
| Agents | LangChain v1 (`create_agent` + middleware) | For tool-calling loops (M6+) |
| Orchestration | LangGraph (`StateGraph`, `interrupt()`, `Command(resume=...)`) | One graph definition, one thread per project |
| Checkpointer | PostgresSaver | MemorySaver only in quick tests |
| LLM | Groq (`openai/gpt-oss-120b`) behind `llm/factory.py` | Deviation from the blueprint: ADR-006 |
| Observability | Langfuse Cloud | Free tier; self-host optional |
| Evaluations | DeepEval + deterministic pytest | ADR-009 |
| Background jobs | Jobs table + worker + polling | No Celery or Redis |
| Supported files | TXT, MD, DOCX, text-based PDF | Max 5 MB; no OCR |
| Authentication | JWT + seeded accounts; PM and TEAM_LEADER | No self-registration |
| Frontend | Keep the existing vanilla JS frontend and connect it to the API | ADR-004 |
| Deployment | Docker Compose: db, api, worker (+ frontend in M9) | Single machine |
| LLM budget | Per-job token limit + daily USD limit | Env variables |

## Non-Negotiable Architecture Rules

1. The database is the source of truth. Graph state is execution progress only.
2. Agents only propose changes (`save_draft_*`). Approval uses PM-only endpoints.
3. Every extracted item has `source_id`, `quote`, `run_id`, `created_by_agent`, `status`, `confidence`.
4. Quotes are verified programmatically; a quote not found verbatim is `unverified` with lower confidence.
5. The Global Supervisor never modifies project data; it only writes recommendations.
6. Every applied plan change requires PM approval, creates a new `plan_version` and an `audit_log` entry.

## Out of Scope

OCR; meeting recording/transcription; automatic external messages; one independent agent per project; automatic resource optimization; full multi-tenant; email notifications.

## Architecture Decision Records

### ADR-002: Deferring Full Project Access Control & Audit Triggers to M2
- **Status:** Approved
- **Decision:** Defer detailed RBAC and audit writes to M2.
- **Consequence:** Every M2 create/update endpoint writes `audit_log` in the same transaction; project-scoped endpoints use `require_project_access`; both are covered by tests.

### ADR-003: Single Alembic head and isolated test database
- **Status:** Approved
- **Decision:** One linear migration chain, enforced by `test_alembic_has_single_head`. Tests run only against `nexus_test` (refuses any database not ending in `_test`), built from the real migrations and cleaned after each test.

### ADR-004: Frontend continues with the existing vanilla JS
- **Status:** Proposed by engineering, needs team confirmation
- **Context:** The prototype was localStorage-only; M2 connected it to the API (login, projects, sources, team, CSV import). No framework was needed for M2 screens.
- **Decision:** Keep vanilla JS (`frontend/`), no React migration. PostgreSQL is the only source of truth; `sessionStorage` holds only the JWT.
- **Revisit:** if M7/M8 screens (diff review, portfolio) become unmanageable, decide within half a day.

### ADR-005: Source ingestion
- **Status:** Approved
- Only extracted text is stored (`sources.content_text`); uploaded files are not kept. Limit 5 MB; unsupported, corrupt, encrypted or empty/scanned PDFs are rejected with 415/413/422. Team CSV import is all-or-nothing and reports errors per line.

### ADR-006: LLM provider is Groq through one entry point
- **Status:** Approved by the team lead
- **Context:** The blueprint proposes Anthropic via langchain-anthropic but isolates the provider behind `llm/factory.py`.
- **Decision:** Use Groq. Agents call only `app/llm/runner.py::run_structured`.
- **Consequence:** LangChain middleware and the Langfuse LangChain callback do not apply to this client; `run_structured` does budget, usage/cost, `agent_runs`, audit and Langfuse tracing explicitly.

### ADR-007: agent_runs, budgets and pricing
- Column names follow `input_tokens/output_tokens/total_tokens/trace_id` (blueprint: tokens_in/tokens_out/langfuse_trace_id).
- Money is Decimal/Numeric(14,8). A run reserves worst-case cost/tokens under an advisory lock before the call.
- Prices come only from `LLM_PRICING_JSON`. No price configured => cost 0 and flagged; the per-job token limit still applies.
- Langfuse is best-effort: metadata whitelist, secrets redacted.

### ADR-008: LangGraph spike contract
- **Status:** Superseded by ADR-029. The spike routes are retained only for compatibility: `start` and `resume` return 410, while `status` reports `retired`.
- Nodes: draft_node -> await_pm_node (interrupt) -> finalize_node. Thread id `project:{id}`.
- Decision = `{decision, comment, decided_by}`; `decided_by` always comes from the JWT, never from the request body; comment required for rejected/modified.
- The business write is idempotent per run_id. API: `POST /projects/{id}/graph/start|resume` (PM only), `GET /projects/{id}/graph/status`.

### ADR-009: Evals
- `evals/metrics.py` is deterministic (quote matching, no LLM judge). DeepEval GEval is added per agent; judge model is `MODEL_JUDGE_EVAL`. `make eval` runs DeepEval and costs money.
- Agent 2 adds `evals/planning_metrics.py` (coverage/linkage/cycle/estimate checks, no LLM judge) plus Golden Project B in `evals/golden/` and a DeepEval "Story Quality" check.

### ADR-010: Agent 2 output is draft-only; review_status is separate from execution status
- **Status:** Approved
- Agent 2 receives only APPROVED requirements and returns local refs (`S1`/`T1`); ids are assigned by `save_draft_plan` and the agent never writes the DB directly.
- `user_stories.review_status` / `tasks.review_status` (`draft|approved|rejected`) are independent of `tasks.status` (`todo|in_progress|blocked|done`): a PM can approve a story while its task is still `todo`.
- Re-running Agent 2 keeps PM-decided rows (a story and its tasks) and matches the surviving tasks positionally per story, so a PM-edited title never creates duplicates.
- `PlanningOutput` (Pydantic) rejects duplicate refs, unknown story/dependency refs, self-dependencies and cycles before persistence.
- `GET /projects/{id}/planning/coverage` is the machine-readable coverage report; it is `clean` only when every approved requirement has an approved story and there are no cycles.

### ADR-011: Agent 2 professional edition (prompt v2, self-correction, context, richer fields)
- **Status:** Approved
- **Context:** M5 shipped a single-pass Agent 2. The PM asked for a more professional agent ("أكثر احترافية") across four directions: a smarter prompt, self-correction, more input context and richer output — while agents stay draft-only and PM-only for ids/statuses/approval (ADR-010 still holds).
- **Decision:**
  - Prompt `agent2_plan_v2.md` (v1 kept): INVEST stories ("so that" benefit), **priority-first ordering** (every high-priority requirement before medium/low), critical-path cap (typically 2–4 tasks, never more than one third, never "first task of every story"), and a concrete rationale per task.
  - Self-correction loop: `app/agents/plan_checks.py` runs deterministic checks on the agent's own output. **HARD** issues (requirement without story, story without task, duplicates, estimate out of range, >8 tasks/story, dependency cycles) that survive → `PlanQualityError` fails the job, nothing reaches the DB or the PM. **SOFT** polish issues (identical estimates, missing order, dependency-order violation, priority-first violation, critical-path problems, missing rationale) are fed back to the model for up to 3 passes × 2 attempts; survivors are recorded in the audit as `plan_soft_issues` and never block the plan.
  - Context input: project brief, meeting transcript and the PM's scope-review comments (`requirements.pm_comment`) reach the agent as size-capped, wrapped untrusted blocks (`source_id=0`), scanned by the injection guard like any other input.
  - Richer fields: `user_stories.plan_order`, `tasks.plan_order` + `tasks.rationale` persisted (migration `9d5c1e8a2b74`); `tasks.is_critical` now comes from the agent; schema enforces order uniqueness (globally for stories, per story for tasks) and rationale length 5..300. Audit snapshots include the new fields; the frontend shows order chips, a "Critical path" badge and the "Why:" rationale.
  - Budget: `LLM_MAX_TOKENS_PER_JOB` 12000 → 80000 (worst case is 6 model calls, reserved pessimistically at 2 chars/token — 12000 rejected every real planning job).
  - Golden Project B bumped to version 2 with four new thresholds (`ordering`, `priority_first`, `critical_path`, `rationale`, all must be true); live Groq run passes 14/14 (`evals/results/agent2-project-b-20261114T200438Z-6afd6007.json`, total_hours_ratio 0.03).
- **Consequence:** a planning job may take up to ~3× longer (correction passes), but a plan that cannot be executed never reaches review, and plans now carry an explicit schedule, backbone and rationale the PM can judge.

### ADR-012: Agent 3 platform integration (M6.1) — draft schedule table, PM approval writes dates
- **Status:** Approved
- **Context:** M6 merged a professional scheduling *library* (CPM, conflicts, capacity, prompts, ~117 tests) with no job handler, API, frontend, persistence or evals — `run_agent3` was unreachable from the app and its LLM calls bypassed `run_structured`.
- **Decision:**
  - New `schedule_drafts` table (migration `c2a9e1f47b35`, chained on `9d5c1e8a2b74` to keep a single Alembic head): `payload` JSON = the full `Agent3Output` dump, plus `project_start/project_end/total_duration_days/conflicts_count/run_ids/review_status/pm_comment/created_by_agent`. Agents write ONLY drafts.
  - Job handler `@register("agent3.schedule")`: refuses when the project has no tasks ("run Agent 2 first") or none is PM-approved — the real plan gate is `tasks.review_status == "approved"`, not a project status (nothing ever sets `plan_review`). Every LLM call goes through a `BudgetedLLM` adapter wrapping `run_structured` (budget, agent_runs, audit, Langfuse); in the normal flow only the explanation is LLM worded, with a deterministic template fallback. Audit action `agent3.scheduling_completed`.
  - PM approval (`POST /projects/{id}/scheduling/{draft_id}/decision`) is the ONLY way `tasks.start/end` are written: exclusively on tasks with `review_status == "approved"` (drafts/rejected stay undated). Note: `locked_by_pm` is set by ANY PM decision and only stops agents from overwriting PM-reviewed content on re-runs — it does not block schedule dating. Rejecting requires a comment. Re-deciding or deciding an older draft → 409; re-runs supersede previous drafts (approved ones stay as history).
  - API is PM-only: `GET /projects/{id}/scheduling` (latest non-superseded draft, 404 until Agent 3 runs) + the decision endpoint. Frontend "Schedule" tab: run button (enabled once plan tasks are approved), job polling, summary/critical path/per-task dates+float/conflicts/capacity/estimates, LLM-vs-template wording badge, approve/reject flow.
  - Fixed cross-project bug: task dependency loading is filtered to this project's task ids. Evals: 4 deterministic scheduling checks on Golden Project B (`evals/tests/test_scheduling_pipeline.py`).
- **Consequence:** the PM sees the computed schedule and can iterate: reject → fix the plan → re-run → approve; dates only ever land on PM-approved tasks through one audited decision.

### ADR-013: Agent 1 smart review (M4.1) — modules, priorities, clarify questions, bulk decisions, coverage gaps
- **Status:** Approved
- **Context:** M4 extracts one requirement per statement with a verified exact quote (ADR-005-era guard kept). Reviewing 30–50 items one by one is the PM's real pain, and nothing tells the PM what the client never mentioned.
- **Decision:**
  - Prompt `agent1_extract_v3.md` (v2 kept): every non-decision requirement also gets a short feature-area `module` (reused labels, consistency over cleverness), a `priority` suggestion (high/medium/low; never on decision items) and, for implied/vague items (confidence ≤ 0.8), ONE `clarify_question` for the PM. Schema validates lengths and collapses module whitespace; the deterministic quote-verification and injection guards are untouched.
  - Persistence: `requirements.module` + `requirements.clarify_question` (migration `d4b7e2c95a61`, chained on `c2a9e1f47b35` — single head). The PM's answer (via edit/decision comment) lands in `pm_comment`, which Agent 2 already reads as context.
  - Bulk review: `POST /projects/{id}/requirements/decision` `{ids, decision, comment}` applies ONE decision to many rows in a single transaction — one Decision row + one audit row (`bulk: true`) per requirement, 404 (nothing written) if any id is missing or belongs to another project, comment required on reject. The frontend groups requirements by module with per-module "Approve all / Reject all".
  - Coverage gaps: `GET /projects/{id}/requirements/gaps` — deterministic (no LLM) match of ~11 standard product areas (EN + AR keywords) against the live (non-rejected) requirements' text + quote; missing areas are review-meeting questions, not facts. Shown as chips in the Scope tab.
- **Consequence:** the PM reviews ~5 groups instead of N items, sees what was never said, and low-confidence items carry their own question — with the same anti-hallucination guarantees as before.

### ADR-014: Coverage gaps are LLM-judged, with the deterministic keyword check as fallback (M4.1)
- **Status:** Approved
- **Context:** The keyword-only gap report produced false verdicts that a human would never make: a school app showed "Performance & scale ✓" because "upload grades" contains "load", and missed "Data & reporting" because the client said "grades and attendance records" without the word "report". Keyword matching judges words; coverage is about meaning.
- **Decision:**
  - `POST /projects/{id}/requirements/gaps/analyze` (PM-only, 409 without requirements) runs an LLM gap analysis through `run_structured` (budget, `agent_runs`, audit `agent1.gaps_analyzed`, Langfuse) with prompt `agent1_gaps_v1.md`. The payload carries the 11 fixed areas (each with a one-line brief) + requirement texts as untrusted DATA; the prompt judges by meaning, forbids inventing areas/ids, and asks for one concrete PM question per missing area.
  - The LLM verdict is sanitised by CODE before storage: invented area names are dropped, `matched_ids` filtered to real requirement ids, and every area keeps a deterministic keyword row as fallback (`source: "llm" | "keywords"` per area).
  - Reports persist per project in `coverage_reports` (migration `e5f8a3b7c6d4`, chained on `d4b7e2c95a61` — single head): data + `meta` (run_id, prompt_version, analyzed_requirements). `GET /requirements/gaps` merges fresh keyword rows with the stored LLM verdicts (recomputing counts) and returns the `llm` block — a page load NEVER re-runs the LLM; only the explicit button does. Analysis is informational: no approval flow, no writes.
- **Consequence:** meaning beats words (the school app now correctly reports performance/security/etc. as unmentioned and reporting as covered), each missing area ships with a ready client-meeting question, and the keyword layer still answers instantly with zero cost before the PM chooses to analyze.

### ADR-015: One-click accept-all with an automatic agent chain (M4.1 UX)
- **Status:** Approved
- **Context:** The PM demoing the platform asked for one button that accepts everything and lets Agents 2 and 3 run by themselves, with the manual buttons kept as an alternative.
- **Decision:**
  - "✓ Accept all & run agents" on the Scope tab performs, in order: bulk-approve every draft requirement → approve the scope → LLM coverage analysis → Agent 2 job → bulk-approve all draft stories and tasks → Agent 3 job, then lands on the Schedule tab. Each step is a normal PM-authorised API call (bulk decisions remain audited per item, `bulk: true`); the chain stops and reports exactly where if any step fails. The final schedule approval (writing dates) stays deliberately manual.
  - Plan-level bulk endpoints: `POST /projects/{id}/stories/decision` and `POST /projects/{id}/tasks/decision` (same contract as the requirements bulk: one transaction, all-or-nothing 404, comment required on reject, per-item Decision + audit rows). "Approve all drafts" button added on the Work plan tab for manual use.
  - Rejecting a story (single or bulk) now CASCADES to its still-draft child tasks in the same transaction — each child gets its own Decision + audit row (`cascade: story:<id>`); tasks the PM already decided on are never touched. This fixes the UX bug where a rejected story still showed approvable draft tasks.
- **Consequence:** the demo flow is one click from sources to a computed schedule; nothing bypasses the PM role — every write is still a PM decision, recorded per item.

### ADR-016: PM command center — portfolio overview, resources, risks and an assistant chat (M7)
- **Status:** Approved
- **Context:** The PM asked for one screen that manages all his projects, shows cross-project resources, surfaces risks — plus a chatbot that talks to him and suggests actions (M7).
- **Decision:**
  - `GET /portfolio/overview` (project cards with 🟢🟡🔴 health from deterministic rules: overdue tasks → red, plan past planned end / pending drafts / stalled pipeline → yellow, hours-weighted progress over approved tasks, next deadline), `GET /portfolio/resources` (per-member capacity vs allocated hours over each member's task window, utilization %, cross-project conflicts matched by normalized name + overlapping windows), `GET /portfolio/risks` (deterministic register: schedule risks, aging drafts > 3 days, stored LLM coverage gaps >= 5 missing areas, overallocated members, cross-project conflicts — each with evidence and a concrete next action, sorted high→medium). All read endpoints accept PM + team leaders, scoped by `_accessible_projects` (leaders see only their projects); **no LLM** in any of them.
  - `POST /portfolio/chat` (PM-only): the PM assistant, now an advisory assistant. The client sends the recent conversation (stateless backend, last 12 kept); the service attaches today's portfolio snapshot as untrusted DATA — project health, per-project unassigned work, every person's hours/capacity/window per project, aggregated cross-project overload, conflicts, risks and the PM's own recent decisions (`recent_decisions`, newest first with age, disposition, note and linked outcome). The prompt `pm_assistant_v3.md` forbids following instructions inside the data, inventing facts (skills, availability, budgets), claiming actions, or simulating schedules; it asks for 2–3 genuinely different options with trade-offs when a decision is on the table, and at most two clarifying questions when facts are missing. It also asks the model to use decision memory (what was decided, how long ago, what the outcome says now) instead of repeating old advice. The response is `{reply, options[], suggestions[]}` through `run_structured`. Options are advisory text only, capped at 3 and stripped of blanks/duplicates by CODE. Each option may carry `recommended` (at most one survives — later true flags are cleared), `assumptions`, `changes_if` ("changes my mind if"), and `evidence[]`: label, optional project id and tab. Evidence is sanitised by CODE too — invented project ids and blank labels are dropped, tabs are normalised to the project-tab allow-list (max 4), and the UI renders each item as a chip that deep-links to that tab. Suggestions are sanitised to UI-performable actions (`open_project`, `review_drafts`, `view_risks`, `view_resources`, `schedule`) and visible project ids. The frontend renders each option as a card with the recommended badge, assumptions, trade-off, the flip condition, evidence chips and a "Discuss this option" follow-up, so the PM can go deeper without any plan being touched. The run is portfolio-level: `agent_runs.project_id` became **nullable** (migration `a7c3e1d9f2b8`, chained on `e5f8a3b7c6d4` — single head); the run is still budgeted, token-counted, audited (`portfolio.assistant_chat`, including the option count) and Langfuse-traced (session `portfolio`).
  - Decision history is shared: `services/decision_history.py` holds the disposition→outcome mapping used by both `GET /supervisor/decisions` and the assistant snapshot, so the Decision center and the chat describe the same outcome with the same words.
  - Frontend: the Portfolio page became a segmented command center (Projects | Resources | Risks | ✦ Assistant) with summary chips, health badges + progress bars, utilization bars, severity-grouped risks, and a chat panel whose suggestion chips route to the actual screens and whose option cards invite a deeper follow-up.
- **Consequence:** the PM sees everything in one screen with zero LLM cost for data; the only LLM call is the explicit chat turn, fully inside the single gateway with all invariants (drafts stay PM-decided; the assistant advises but never acts). Advice is now auditable at a glance: every option says what it assumes, what would change the recommendation, and which project tab proves it.

### ADR-017: Frontend polish — dark mode, Arabic/RTL, and portfolio charts (M8)
- **Status:** Approved
- **Context:** The PM asked for a more professional dashboard: dark mode, an Arabic/RTL interface, and charts before the delivery/Gantt work.
- **Decision:**
  - **Dark mode** via a `[data-theme="dark"]` override of the CSS variables only (surface/ink/line/tints get dark values; the navy sidebar is already dark). Toggle in the topbar (🌙/☀️), persisted in `localStorage` (`nx-theme`), applied before first render (`applyPrefs` sets `data-theme` + `theme-color` meta). No component styles changed — only variables.
  - **Arabic/RTL**: topbar toggle (ع/EN), persisted in `localStorage` (`nx-lang`). `dir="rtl"` + `lang="ar"` on `<html>` flips the flex layout automatically; the mobile drawer gets an RTL override. Translation is done by **DOM translation after each render**: a dictionary of exact text-node matches plus regex rules for dynamic strings (counts, dates, health reasons) walks the rendered tree — no template was rewritten, so a missed string degrades to English instead of breaking. Dates render in the Arabic locale; the LLM assistant answers in the language the PM writes in (prompt rule).
  - **Charts (pure SVG/CSS, zero libraries)**: a health donut + legend and a "progress by project" bar chart on the Projects tab, "utilization by person" + "capacity per week" bars on Resources, and a "risks by type" bar chart + severity donut on Risks.
- **Consequence:** the same UI presents professionally in both themes and both languages, and the portfolio reads at a glance — with no new dependency and no risk to the deterministic backend.

### ADR-018: Delivery tracking — the PM records execution; Gantt on the Schedule tab (M9)
- **Status:** Approved
- **Context:** The schedule produced real dates but nothing recorded what actually happened. The PM asked for a Gantt view plus delivery tracking (list position #1 on the roadmap). Teammate Agent 4 work (plan approval gate, plan_versions) lives on separate branches — no feature overlap.
- **Decision:**
  - **One PM-only endpoint**: `PATCH /projects/{project_id}/tasks/{task_id}/progress` (planning router) validates a `TaskProgressUpdate` {status: todo|in_progress|done, progress_pct 0-100 optional}. Rules: `todo → 0%`, `done → 100%`, `in_progress` keeps the current percent unless one is sent. Draft or rejected tasks get 409; unknown task 404; non-PM 403. Service: `app/services/delivery.py` (`update_task_progress`); audit action `task.progress` with before/after.
  - **Gantt on the Schedule tab** (frontend, no libraries): rows for **approved, dated tasks only**, positioned by the project window (min start → max end). Bar colors: done → green, critical-path → orange, else blue; overdue (end < today, not done) gets a dashed red outline and row accent; a red "today" marker spans the tracks; each bar shows a white progress fill + percent label. Row layout is two-line (label + controls above, full-width track below) so it holds up at narrow widths and in RTL (`margin-inline-start` / `inset-inline-*` are direction-aware).
  - **Controls per row**: Todo / ▶ Start / Done buttons plus a percent input with a "%" button (sets in_progress with the given percent); every action PATCHes and re-renders. Summary chips: hours-weighted overall progress, done/total, in progress, overdue.
  - **Zero extra wiring for the portfolio**: the command center's hours-weighted progress already reads task status/progress_pct, so delivery updates flow into the PM's portfolio automatically (verified live: task → 100% ⇒ project card 12%).
- **Consequence:** the loop plan → approve → execute → see progress closes with one audited endpoint; agents still never write execution progress, and no new table or migration was needed.

### ADR-019: PDF export — deterministic reportlab report (M10)
- **Status:** Approved
- **Context:** The PM asked to export the project as a PDF (roadmap #2). The report must match what the UI shows, be printable for stakeholders, and handle Arabic project names.
- **Decision:**
  - **Server-side, dependency-light**: `GET /projects/{project_id}/report.pdf` (PM-only) builds the bytes with **reportlab** — no browser printing tricks, no LLM. `arabic-reshaper` + `python-bidi` fix shaping/order (reportlab does no bidi), and the bundled **Amiri** TTFs (`app/assets/fonts/`, Regular + Bold, ~830KB committed) cover Latin *and* Arabic in one font — verified via the TTF cmap before choosing it (Noto Naskh Arabic lacks Latin letters).
  - **Content mirrors the app's own numbers**: header (project, status, generated timestamp), summary table reusing `project_card` (health + reasons, hours-weighted progress, execution window, next deadline, task counts, pending drafts, overdue), a drawn **Gantt** (same colors/logic as the M9 UI: green done, orange critical, red overdue dot + today line), a full tasks table (assignee, dates, status, %, critical flag) and the project's risks from the M7 register with suggested actions.
  - **Frontend**: "⬇ Export PDF" button on the project header; the download is a `fetch → blob → object URL` (the JWT goes in the Authorization header, so a plain link would not authenticate).
  - Deterministic footer states the governance rule: agents never write progress, dates or decisions.
- **Consequence:** stakeholders get a shareable status report that always matches the database; no new service or migration, and Arabic content renders correctly.

### ADR-020: Change management — approved items change only via audited change requests (M11)
- **Status:** Approved
- **Context:** After the PM approves a task it is locked — but real projects change: deadlines move, estimates grow, work is reassigned. The PM asked for proper change management (roadmap #3, "كبير"). Teammate Agent 4 plan-versions work is merged separately (ADR-021); no overlap with M11.
- **Decision:**
  - **New table `change_requests`** (migration `d9e4f7b2c5a3`, chained on the single head): project, kind (`task_update`), target task, a field-level **payload diff** (`before`/`after`, only fields that actually change), a stored **impact** (computed at proposal time), reason, status `draft|approved|rejected`, created_by/reviewed_by/at.
  - **Deterministic impact analysis by code** (`analyze_task_change`): delaying an end date flags the delay; a **critical-path** task delay is high severity and notes the project end moves; **dependent tasks** (from `task_dependencies`) that would need their windows shifted are listed; pushing a start into the past is low; changing the estimate or assignee triggers a **capacity check** — the assignee's hours in the affected window vs their weekly capacity (high when over). Overall severity = worst finding. No LLM.
  - **API (PM-only)**: `GET /projects/{pid}/changes[?status=]`, `POST /projects/{pid}/changes` (propose; draft tasks get 409 — they are edited in review, approved tasks only here), `POST /projects/{pid}/changes/{id}/decision` (approve applies the change and writes audit `change.decision` with the applied snapshot; reject closes it untouched; re-deciding is 409). Proposals write audit `change.proposed`.
  - **Frontend**: a new **Changes** tab (chips: open / high-impact / applied) listing each request with its diff table, impact findings and Approve & apply / Reject buttons; approved tasks in the Work plan get a **"Change…"** button that opens a propose modal (title, estimate, dates, assignee, reason). Proposing jumps to the Changes tab with the computed impact in the notice.
- **Consequence:** approved scope is never mutated silently — every change is proposed with its consequences, decided once, applied atomically and audited; agents still never write changes.

### ADR-021: Plan approval gate + Agent 4 review (M6-B)
- **Status:** Approved
- **Context:** M6.1 stores Agent 3 output as a schedule draft that the PM approves. The teammate m6-B work adds the missing review layer: a versioned snapshot of the whole plan, an Agent 4 review that stores risks and rule findings, and one PM decision that approves the plan as a unit. Merging both flows required an explicit contract (see docs/plan-approval.md).
- **Decision:**
  - **plan_versions + risks tables** (migration `9d4e6a8c1b25`, re-chained on the single head after the merge): one open draft per project, immutable once decided, full JSON snapshot plus diff from the previous version.
  - **Hybrid Agent 3 job:** one `agent3.schedule` run persists BOTH artifacts from the same Agent3Output - the M6.1 `schedule_draft` (PM approval writes task dates, unchanged) AND a draft `plan_version` that feeds Agent 4. It then queues `agent4.review` (one active review per project). Agents still never write task rows.
  - **Agent 4 (LangGraph)** reviews the snapshot with tools and writes draft risks with evidence refs; deterministic plan rules may raise but never lower the agent verdict.
  - **Plan gate (PM-only API):** approve/reject a plan version through a LangGraph interrupt; approval is the only path that promotes a version to approved. Checkpoint tables are created at runtime by the saver (no migration).
  - **Plan review screen (M6 screens item):** a PM-only tab that shows the version stack, the snapshot KPIs, Agent 4's verdict/findings, the approval warnings, both diffs (vs previous, vs approved), the per-version risks and the planned tasks; the gate moves open → waiting → approve/reject in the same screen with an explicit acknowledgement when warnings exist.
  - **Evidence:** Golden Project C (`evals/golden/project-c-*`) pins a 15-day CPM, one intended overallocation and the exact rule set/verdict floor in 4 deterministic tests; the live DeepEval tool-correctness run passes 3/3 on Groq (`evals/results/agent4_tool_correctness.json`).
  - **Loop budget:** a real review reports 8-12k tokens and each turn costs several graph steps, so the summary trigger is 60000 (12 kept messages) and the graph limit is 120; the old 3500/40 pair compacted the context mid-review and restarted it. All three are env-overridable (`AGENT4_SUMMARY_TRIGGER_TOKENS`, `AGENT4_SUMMARY_KEEP_MESSAGES`, `AGENT4_MAX_GRAPH_STEPS`).
- **Consequence:** the plan is reviewed and decided as a whole before execution, and risks are stored and auditable. The separate Schedule tab approval was retired in ADR-025.

### ADR-022: Agent 4 professional edition - deterministic review brief, advisory recommendation, risk-consistent verdict
- **Status:** Approved
- **Context:** The PM asked for a more professional Agent 4. The first version could read the plan but had to do its own arithmetic, wrote a verdict with no confidence or advice, and could technically record a critical risk and still call the plan ready. A reviewer the PM can trust must be consistent, auditable and cheap on tokens.
- **Decision:**
  - **A deterministic brief in code** (`services/plan_health.py`, exposed as `get_plan_health`, the first read): delivery signal (`on_track|at_risk|late`), days late/early, critical-path share, zero-float count, total estimate hours, per-member workload with utilization and critical tasks, the longest dependency chain, tasks scheduled with fewer hours than their estimate, dependency timing problems (including missing dependencies), and a ranked `attention` list (max 10). Pure function, unit-tested, deterministic.
  - **A richer review** (`PlanReviewDraft`): advisory `confidence` (`low|medium|high`), `recommendation` (`approve|approve_with_changes|revise`) and up to 5 `open_questions`. `recommendation: approve` with a non-ready verdict is rejected by a model validator, so the review cannot contradict itself; when the agent omits the recommendation, the tool derives it from the verdict.
  - **A second verdict floor from the risk register:** a saved `high` risk forces at least `needs_attention`, a `critical` risk forces `blocked`. When that floor raises the agent's verdict, the summary says it was raised by "your own saved risks"; the automatic-checks message is unchanged.
  - **Prompt v2** (`agent4_review_v2.md`): five review dimensions, severity/likelihood anchors, an explicit verdict rubric, a risk quality bar (cause + consequence + mitigation), `save_draft_risks` capped at 8 per call, and the existing injection-safety rules. A drift test asserts the prompt still names every tool and the current prompt version.
  - **UI:** the Plan review card shows verdict, recommendation, confidence, findings, open questions and the review source/time, and escapes the LLM summary (agent text is untrusted).
- **Consequence:** Agent 4's numbers are reproducible, its advice is explicit but never a decision, and its verdict cannot be softer than the risks it saved. No schema migration: the new fields live inside the plan snapshot JSON.

### ADR-023: A plan-review screen never shows a stale job; the demo always loads the current UI
- **Status:** Approved
- **Context:** After an API restart the review poller stopped on its network error and left `planReviewJob` at its last snapshot (`queued`, 10%), so the PM saw "Working..." forever and could not start a review. Separately, the frontend is a static `app.js` with no cache headers; a browser kept serving an older file, so a UI fix was invisible during a demo.
- **Decision:** On entering the Plan review tab, reconcile the stored job with `GET /projects/{id}/jobs` (a finished job replaces the stale snapshot; a missing job clears it); when a poll fails for any reason other than `unauthorized`, drop an active job and re-render instead of freezing. Load `app.js` with a per-load query string and `styles.css` with a version query so a local/demo browser always executes the current files.
- **Consequence:** The screen follows the server, never a client-side guess; the PM can retry immediately after a failure. The single frontend file is re-fetched on each load (negligible on localhost and guaranteed fresh for demos).

### ADR-024: Agent 4 confidence is capped by evidence, and the plan's facts are visible on their own
- **Status:** Approved
- **Context:** v2 could still claim `high` confidence while the plan had no team, no target end date or unassigned tasks - the reviewer would sound certain about evidence it never had. `blocked` could also pair with `approve_with_changes`, and the deterministic numbers that justify a verdict were only visible inside the agent's context, not to the PM. Separately, a Groq free-tier 429 during a demo could leave the PM with no review at all.
- **Decision:**
  - **Evidence-capped confidence** (`services/plan_health.confidence_cap`): no scheduled tasks cap it at `low`; no target end date, no team capacity or unassigned tasks cap it at `medium`; `high` requires all of them to be present. `cap_confidence` can only lower what the model asked for, never raise it, and records each reason as a `limitations` entry on the review (filled by the tool/rules, never by the model).
  - **Verdict-consistent recommendation:** the schema now rejects any recommendation other than `revise` (or none) for a `blocked` verdict, and the tool coerces it with an explicit note instead of failing the run.
  - **`GET /plan/versions/{v}/health` (PM only):** returns the same deterministic `plan_health` brief plus the `confidence_cap` for a stored version, with no LLM call. The Plan review screen renders it as a **Plan health** card (delivery signal, days late/early, critical share, zero-float, overloaded members, estimate hours, ranked attention points, evidence cap).
  - **"Automatic checks only" button:** posts `POST /plan/review` with `{rules_only: true}`, which the existing worker path already supports: instant, free and always available when the model is rate-limited. The review is saved with `source=rules` and the same capping/consistency rules.
  - **Prompt v3** (`agent4_review_v3.md`): states the confidence-evidence rule and the blocked⇒revise rule; v1/v2 stay for history.
- **Consequence:** a review can no longer overstate its evidence or contradict its own verdict, the PM can see and verify the numbers behind a verdict without paying for a model call, and a rate-limited demo still produces a real stored review. No migration: all new fields live in the plan snapshot JSON.

### ADR-025: Generated schedules are published through Plan Review

The Schedule tab presents Agent 3's preview alongside the live Gantt. The legacy decision endpoint returns `410 Gone` for PMs. Existing schedule previews, historical decisions, and published task dates are retained. Version approval checks current planning inputs again and requires acknowledgement of the warnings shown to the PM. Versioning for later manual task changes is tracked separately in PR 1B.

### ADR-026: Manual task changes are published through Plan Review

Accepting a change to an approved plan creates a linked draft version and schedule preview. Plan Review publishes the edited task fields and recalculated schedule in one transaction. The previous plan stays live during review and after rejection. Historical change requests keep their recorded outcomes. Accepted exact date windows carry forward as scheduling constraints.

### ADR-027: Execution updates, rebuilds and decisions stay behind the Plan Review gate

Execution updates are interpreted and stored (category, severity, confidence, suggested action), but the interpreter only flags execution state and notifies the PM; it never writes a task date. A selective rebuild re-runs the deterministic Agent 3 scheduler with published windows pinned for locked/completed/in-flight work and blocked/overdue not-started work restarted from today, then emits exactly one successor draft with a real diff. Decision options are computed from the approved plan, live tasks, team load and milestones; applying one turns it into rebuild constraints and is recorded as `applied` only after the draft exists. Rebuilds and decision applications return `409` while another draft is open, and both publish only through Plan Review. Consequence: the PM gets a closed execution -> decision loop without a second approval path; there is no automatic event -> rebuild and no undo, so a correction is always a new change draft.

### ADR-028: Re-approving an approved scope is a typed 409, and accept-all checks the gate first

**Status:** Approved

A second `POST /projects/{id}/scope/approve` (double click, or accept-all after the scope was already approved) used to hit the gate's generic "not waiting" branch, so the UI stopped the whole chain even though the desired state was already true. The endpoint keeps returning 409 — there is no second write path — but when the completed gate recorded `outcome=approved` and `written=true`, the detail is `{"code": "scope_already_approved", ...}`. No graph resume happens, so no second `scope.approved` audit row is written. The frontend accept-all now reads `GET /scope/status` first and skips the approve call when `gate == "completed"`. Consequence: repeating the action is safe and the chain continues; only a real gate failure stops it.

### ADR-029: Unified orchestration and PM-approved stale rebuilds

**Status:** Approved

- **One worker-owned graph:** `orchestrator.run` executes the Agent 1 → scope gate → Agent 2 → story/task review → Agent 3 → Agent 4 → plan gate flow on thread `project:{id}`. Agent stages reuse their existing persistence services. The graph state carries execution IDs and routing state, not project content.
- **One persisted job across PM gates:** scope and plan decisions use the existing PM APIs and business writers, persist the decision, and requeue the same job. Agent 2's item review parks the job until the existing review rules are satisfied. The worker checks the database decision before resuming; stage retry budgets and timeouts are independent.
- **Stale markers are passive:** active-project source uploads and execution events create markers; they do not run a rebuild automatically. A PM explicitly calls `/projects/{id}/orchestrator/rebuild`. The service starts from the earliest unresolved stage (extraction, planning, scheduling, risk), captures a marker high-water ID, refuses an existing draft, and resolves covered markers only after plan approval. A rejection leaves the published plan and markers unchanged.
- **Execution-event routing:** scope additions mark extraction stale; delay, blocker, resource, progress and completion events mark scheduling stale; high/critical general events mark risk stale (covered by `test_active_execution_event_records_stage_marker`).
- **Published-plan safety:** rebuild drafts diff against the currently approved plan. Risk-only rebuild starts from an idempotent copy of the approved snapshot. PM-locked, explicitly locked, completed and in-flight task windows remain pinned where dates are available. Accepted change requests continue to stage their own single Plan Review draft and do not add a second rebuild path.
- **Spike retirement and checkpoints:** the old start/resume endpoints return 410 and status reports `retired`. Spike checkpoint rows are renamed non-destructively to a `:legacy-spike` thread. The archive utility is restricted to `nexus_test`; any other database requires explicit user approval, a target-specific guard change, a verified backup, schema/version checks, and a test-clone run before operation.
- **Schema and verification:** migration `e6f7a8b9c0d1` adds plan origin keys and stale markers; `e7f8a9b0c1d2` adds per-stage job resume fields. Full suite passed on `nexus_test` with 701 tests and 2 warnings.
- **Known limitation:** stale markers require a PM-started rebuild; the orchestrator is deliberately internal and has no frontend controls. The PM-facing path for re-planning is a decision (Decisions → **Record & apply rebuild**), which stages the same Plan Review draft.

### ADR-030: Supervisor recommendations have no separate edit-and-accept endpoint

**Status:** Accepted limitation

The Supervisor disposition endpoint (`POST /supervisor/projects/{id}/recommendations/decision`) records `approve|reject|modify|request_info|defer` without touching tasks or plan versions, preserving the rule that the supervisor only recommends. Applying an approved disposition goes through the one existing change pipeline: `POST /supervisor/projects/{id}/decisions/{decision_id}/proposed_changes` creates a normal `change_requests` row, and `POST /projects/{id}/changes/{change_id}/decision` accepts it (including `edit_accept` with `edits`). There is deliberately no supervisor-specific edit-and-accept endpoint; a PM who wants to change a supervisor proposal first edits it in the Changes tab, where the stored diff, deterministic impact and Plan Review gate already apply. Consequence: one change pipeline and one approval gate remain authoritative, at the cost of one extra screen when editing a supervisor proposal before accepting it.

### ADR-031: Supervisor facts reflect live state - resolved blockers and cross-project load

**Status:** Approved

- **Blockers are resolved by state, not by a separate endpoint.** `execution_events` gains `resolved_at` / `resolved_by` (migration `a9c4e2f7b1d3`). When the PM moves a task out of `blocked` via `PATCH /projects/{id}/tasks/{id}/progress`, the open `blocker` / `blocker_note` events for that task are closed with the PM's email. The event rows are kept for history; `project_facts()` reads only `resolved_at IS NULL`, so `stale_blocker` stops firing once the blocker is actually solved. A partial index on `(project_id, target_task_id)` for unresolved blocker events keeps the lookup cheap.
- **Overload is measured across projects, not per project.** `person_overloaded` previously saw each project's utilization separately, so a person at 60% in one project and 70% in another never alerted. `cross_project_overload_from_rows()` in `portfolio.py` groups resource rows by normalized person name and flags a person when their summed weekly hours exceed their capacity; `project_facts()` marks every membership row of that person as overallocated so the existing rule fires.
- **Tests:** `test_blocker_resolution.py` proves the alert appears while blocked and disappears after the transition, and that unrelated progress updates resolve nothing. `test_supervisor_cross_project.py` proves two sub-capacity projects combine into one overload alert.

### ADR-032: Portfolio supervision is a deterministic rule layer, not a fifth agent

**Status:** Approved

- **Rules own the facts:** `app/supervisor/rules.py` evaluates approved tasks, milestones, execution events, risks and resource load across every project the PM can see. Each alert carries its evidence (rule, project, subject id, severity) and a stable ordering; the same database state always produces the same alerts.
- **The model only phrases them:** `app/supervisor/recommend.py` asks the LLM for a `reason` and `impact` per alert. A response whose count or order does not match the deterministic list is rejected, so the model cannot invent, drop or reorder a recommendation. Every run is still recorded in `agent_runs` with its own prompt version.
- **PM-only surface:** `GET /supervisor/recommendations` requires the PM role and returns recommendations, not actions. The Decision center tab renders them next to the portfolio. Each alert carries `project_name`, `severity`, `subject`, `suggested_action` and rule-specific facts (end date and days overdue; risk title, likelihood and mitigation; blocker age, summary and task; member load and cross-project total; milestone due date and unready tasks), so the UI shows a labeled evidence grid instead of raw JSON alone. Summary counts, severity/project filters and a recommended next step keep the screen usable as the number of alerts grows. A PM disposition (`approve`, `reject`, `modify`, `request_info`, `defer`) is recorded with an inline note through `POST /supervisor/projects/{id}/recommendations/decision`; an approved disposition may open a normal change draft via the existing change service. The supervisor never writes a task date, publishes a plan, or bypasses Plan Review.
- **Notification loop:** `run_supervisor_cycle` runs on the worker cycle under a PostgreSQL advisory lock, creates one PM notification per rule/subject pair, and sets `link_tab="supervisor"`. Clicking the notification marks it read and opens the Decision center. The cycle is idempotent: an existing notification for the same project, rule and subject is not duplicated.
- **Verification:** `scripts/verify-demo.ps1` asserts the route is registered in the OpenAPI schema instead of generating a recommendation, keeping the pre-flight free of LLM calls. Unit tests cover rule thresholds, wording-count rejection, disposition recording and notification de-duplication.
- **Consequence:** portfolio-level advice is explainable and reproducible, and every recommendation remains a PM decision. The layer is not an autonomous agent, it does not poll for new facts outside the worker cycle, and it cannot apply a change without an explicit PM disposition plus the normal Plan Review path.

### ADR-033: Project-scoped knowledge graph with deterministic GraphRAG grounding

**Status:** Approved

- **Context:** Agents already read relational rows and free-text notes, but questions such as "what depends on this task?" or "which risks touch the login work?" were answered by ad-hoc SQL or by a model improvising over prose. The project needed a connected view of its own data without new infrastructure, without embeddings, and without giving a model a way to assert relationships that do not exist.
- **Decision:**
  - **PostgreSQL is the graph store** (migration `b7d1e4f2a6c9`). `knowledge_nodes` holds project-scoped entities with `node_type`, an optional `(entity_table, entity_id)` back-reference, a label, a `canonical_key` and JSONB metadata. `knowledge_edges` holds directed, project-scoped triples with `relation_type`, `extraction_method`, `confidence`, `verification_status`, reason, evidence source/text and reviewer columns. `knowledge_extraction_runs` records each incremental rebuild.
  - **Constraints are the first line of defence:** unique `(project_id, node_type, canonical_key)` and `(source_node_id, target_node_id, relation_type)`, no self-loops, project/endpoint cascades, a partial index for `candidate` edges, and indexes on both endpoints plus `(project_id, relation_type)` so traversal stays index-backed.
  - **Deterministic builder owns the verified facts** (`services/knowledge_graph_builder.py`): source → requirement → story → task, dependencies, assignee, milestone, risk evidence refs, execution events, decisions, change requests and plan versions are derived from real FKs or stored `evidence_refs` and are `verified` by construction. Re-running is idempotent via upsert.
  - **The only model-written edges are candidates** (`agents/graph_extraction.py`): structured output over new note/transcript/file sources, source text wrapped as untrusted, every quote verified and confidence capped. The extraction schema has no status field; the save path hardcodes `candidate`, `extraction_method="llm"` and the evidence source/text.
  - **Reads are project-scoped and bounded** (`services/knowledge_graph_query.py`): every helper takes an explicit `project_id`; the recursive CTE clamps depth to 1–3, caps the result at 200 nodes/400 edges, treats a foreign start node as missing, and joins both edge endpoints on `project_id` so a corrupt cross-project row cannot leak a foreign node. `ILIKE` terms are escaped so input cannot act as a wildcard.
  - **GraphRAG invents nothing** (`services/graphrag.py`): terms → the existing project-notes retrieval → anchors from note hits and ranked label search → bounded traversal → capped, ranked entities/edges with per-edge ids. The bundle carries evidence, citations, reasoning paths, `truncated`, and a confidence that is `high` only when every returned edge is verified, `medium` when a candidate is present and `low` otherwise. There is no LLM call in the module.
  - **API and UI:** `GET /projects/{id}/knowledge-graph/{overview,nodes,nodes/{id},nodes/{id}/subgraph}` and `POST /query` are available to any project member; `GET /candidates` and `POST /edges/{id}/verify` are PM-only and audited; `POST /rebuild` is PM-only, returns a `202` job and reuses an already-active rebuild instead of stacking. The PM **Knowledge Graph** tab renders the subgraph, node detail, an ask-the-graph panel and candidate review.
  - **Agent 4 gets two on-demand reads:** `get_entity_relationships` (1-hop neighbours with labels, evidence and verification status) and `retrieve_graph_context` (the bounded bundle). Both are excluded from the pre-bundled review evidence; the prompt states that a `candidate` edge is unverified model output and that `confidence`/`verification_status` are authoritative.
  - **Triggers are best-effort:** source uploads, requirement/story/task decisions and execution events enqueue a rebuild inside a savepoint, so a graph failure never fails the user request. Only one rebuild per project is active.
  - **Evidence:** `test_knowledge_graph_api.py` (auth, project isolation, review audit, idempotent rebuild), `test_knowledge_graph_tools.py` (tool schemas carry no ids; runtime project wins), `test_knowledge_graph_security.py` (an injected LLM cannot create a verified edge; GraphRAG downgrades to `medium`), `test_knowledge_graph_performance.py` (`EXPLAIN` proves the traversal is index-backed at 500 nodes, no sequential scan) and `test_graphrag_grounding_eval.py` (every cited edge exists in the bundle; no relationship means explicit `low` confidence). The opt-in `evals/test_deepeval_graphrag_grounding.py` adds a judge-scored groundedness case plus a negative control proving the metric rejects an invented blocker/approval; it skips without `GROQ_API_KEY`.
- **Consequence:** the graph is derived, not authoritative — the PM review is the only path from `candidate` to `verified`, and an unverified edge visibly lowers confidence instead of being presented as fact. v1 deliberately has no embeddings and no fuzzy entity merge (exact canonical keys only), and LLM extraction is best-effort per source; those are the next graph improvements, not hidden behaviour.

## Decision Log

| Date | Decision | Reason |
|---|---|---|
| 2026-10-29 | Remove duplicate initial migration | Two root heads |
| 2026-10-30 | LLM provider = Groq | Team choice; isolated behind factory |
| 2026-10-30 | Graph decider taken from JWT | Prevent PM impersonation |
| 2026-11-13 | Agent 2 draft-only, separate review_status (ADR-010) | Keep PM decisions independent of task execution |
| 2026-11-14 | Agent 2 professional edition: prompt v2, self-correction, context, richer fields (ADR-011) | PM requested "أكثر احترافية"; live Groq eval passes 14/14 thresholds |
| 2026-11-15 | Agent 3 platform integration: schedule_drafts, PM approval writes dates (ADR-012) | M6 was an unintegrated library; live e2e proves draft → approve → 16/16 dated |
| 2026-11-15 | Agent 1 smart review: modules, priorities, clarify questions, bulk decisions, coverage gaps (ADR-013) | PM asked for something more useful than item-by-item review; live e2e passes |
| 2026-11-17 | Coverage gaps upgraded to LLM-judged with keyword fallback (ADR-014) | Keyword false positives ("upload" → Performance ✓); live Groq e2e judges meaning correctly |
| 2026-11-17 | One-click accept-all + automatic agent chain; story-reject cascades to child tasks (ADR-015) | PM asked for accept-everything + auto-run Agents 2/3 with manual buttons kept; live chain e2e passes |
| 2026-11-17 | PM command center: portfolio overview/resources/risks + PM assistant chat (ADR-016) | PM asked to manage all projects, resources and risks in one screen with a chatbot that suggests actions; live Groq chat e2e passes |
| 2026-11-17 | Frontend polish: dark mode + Arabic/RTL (DOM translation) + SVG portfolio charts (ADR-017) | PM asked for a more professional dashboard; both toggles persist, charts are dependency-free |
| 2026-11-14 | Plan approval gate + Agent 4 (ADR-021, see docs/plan-approval.md) | Agents draft, only the PM-gated writer approves; rules can raise but never lower the agent's verdict |
| 2026-11-18 | Delivery tracking: PM-only PATCH task progress + Gantt on Schedule tab (ADR-018) | PM asked for a Gantt + execution tracking; todo→0/done→100 rules, audited, portfolio auto-syncs |
| 2026-11-18 | PDF export: server-side reportlab report with bundled Amiri font (ADR-019) | PM asked for PDF export; report mirrors the DB (no LLM), Arabic shaping handled |
| 2026-11-18 | Change management: approved tasks change only via audited change requests with computed impact (ADR-020) | PM asked for proper change management ("كبير"); draft→decide flow with deterministic impact, applied changes audited |
| 2026-11-22 | Agent 4 professional edition: deterministic review brief, confidence/recommendation/open questions, risk-consistent verdict floor (ADR-022) | PM asked for a more professional Agent 4; every number is now computed by code and a review cannot contradict its own risk register |
| 2026-11-24 | Plan review never shows a stale job; `app.js` cache-busted per load (ADR-023) | A stopped poll left "Working..." forever after a restart and a cached script hid UI fixes; the screen now follows the server |
| 2026-11-24 | Agent 4 confidence capped by evidence + verdict-consistent recommendation + Plan health endpoint/card + "Automatic checks only" (ADR-024) | A review must not sound certain about missing data; the PM can see the numbers behind a verdict for free and a rate-limited demo still saves a real review |
| 2026-12-02 | Execution updates, selective rebuild and computed decision options all publish through Plan Review (ADR-027) | Execution drift must feed the PM's decision without giving an agent a write path; one gate and one draft at a time keeps before/after auditable |
| 2026-12-03 | Re-approving an approved scope returns 409 `scope_already_approved`; accept-all skips the approve call when the gate is completed (ADR-028) | A repeated action must not stop the one-click chain or write a duplicate audit row |
| 2026-12-04 | Unified agent orchestration uses persisted PM gates; stale markers require an explicit PM rebuild (ADR-029) | One resumable job connects the agent stages while the existing approval path remains the only publisher |
| 2026-12-04 | Blocker events are resolved by the task leaving `blocked`; supervisor reads only unresolved blockers, and overload is aggregated across projects (ADR-031) | A hardcoded `open` status produced permanent false `stale_blocker` recommendations after the blocker was solved, and per-project utilization hid people over capacity across two projects |
| 2026-12-04 | Portfolio supervision is a deterministic rule layer with LLM phrasing only; dispositions stay PM decisions (ADR-032) | Advice must be explainable and reproducible, and the supervisor must never write a plan |
| 2026-12-06 | Project-scoped knowledge graph + deterministic GraphRAG: verified FK edges, candidate-only LLM concepts, bounded cited retrieval (ADR-033) | Agents needed connected project facts and citable relationships; a model may propose a concept but only PM review can promote an edge, and a bundle never contains a row outside its project |
