# NEXUS: Handoff

## State
All milestone work through M11 and M6-B is merged to `main`, together with the M12 loop (execution
updates, selective rebuild, decision engine). `main` carries PR #73 (`420a78b`), PR #74
(`ede49b3`), PR #75 (`e2b3be2`), PR #76 (`e88f3f2`, the v4 freshness follow-up), PR #78
(`66ef1b9`, batched Agent 2) and PR #79 (`32b55e7`, the batched-planning sizing/retry fix). A
milestone is DONE only with evidence recorded below.

- **Schema:** `d4e5f6a7b8c9`, one Alembic head. Never leave a second head.
- **Demo project 17 "Mousa yal3b":** v1-v3 `superseded`, **v4 `draft`** + Agent 4 review
  (`needs_attention` / `approve_with_changes` / `medium`), gate `waiting_for_pm`, 12 approved tasks
  / **0 dated**, 0 changes, 4 draft risks, 0 warnings, target end date `2026-12-17`, milestone
  `Pilot release` due `2026-12-10`. The approval is the live demo moment.
- **Demo snapshot:** `backups/nexus-2026-12-02-pre-demo-v4.dump` (sha256
  `3C6B6103BC4922C2415545864581797A3F6242B48AD047D04270B6AAEE95777F`) - the newest dump, so
  `restore-demo.ps1` picks it by default.
- **Verification:** backend **677 passed** (CI on PR #79); `verify-demo.ps1` **READY - 22/22**;
  `api`, `worker` and `db` are healthy.

## Delivery polish (2026-11-25)
- [x] **README rewritten for a reader who has never seen the repo**: why, the 9-stage flow with its PM gates, an ASCII architecture diagram, the code-enforced design rules (validated tools, deterministic facts, evidence-capped confidence, verdict consistency, server-side budgets, injection guard, audit log), quick start with demo accounts, test commands, repo layout, docs index, and an honest "known limitations / next phase" list
- [x] **CI added** (`.github/workflows/ci.yml`) - three jobs on every push and PR: `backend` (PostgreSQL 16 + pgvector service, single-Alembic-head guard, `python -m pytest -q`), `evals` (deterministic golden A/B/C + scheduling + Agent 4 tool-correctness, no API key), `frontend` (`node --check` on `app.js`/`auth.js`). The backend job reproduces `make test` semantics via `TEST_DATABASE_URL` on `localhost:5432/nexus_test`, which is the documented conftest priority
- [x] **Demo script rewritten** from the M2/M3 stub to the full M2 → M6-B flow (12 acts, ~12 min) with the exact UI labels, the "Automatic checks only" rate-limit fallback, a pre-flight checklist, a failure→fix table, the `inputs_changed` gotcha, and a reset recipe
- [x] **Disabled tabs renumbered** `Updates (M7)` / `Decisions (M8)` → `Updates (next)` / `Decisions (next)` (they clashed with the completed M7 command center and M8 polish milestones), and they now go through `t()` so the labels and the tooltip ("Planned for the next phase") are translated in Arabic instead of staying English. *(Superseded by M12: both tabs are live.)*
- [x] **CI contract fixed and verified**: the first runs exposed a stale eval expectation, not a product bug - `save_plan_review` has returned a `notes` list since ADR-024, so the exact-match outputs in `evals/tests/test_agent4_tool_correctness.py` now include `notes: []` for the sample and clean snapshots. `deepeval` is pinned to `>=4.3,<5` (4.x is the tested API; `<4` crashes at import against current `sentry-sdk`). The evals step now writes `FAILED`/`ERROR` names into the check annotation, so a red run is readable without the logs. Verified on GitHub Actions: run `45722965533` (commit `ccc8360`) - backend (607 tests), deterministic evals (55) and the frontend syntax gate all pass; the README carries the CI badge

- [x] **ADR-025 alignment (PR 1A)**: the legacy Schedule decision endpoint now returns `410 Gone`, so Schedule is preview-only and Plan review is the single decision point. The README stage table, the gate section and the limitations list were updated (the "two approval paths" debt is gone), and the demo script documents the `inputs_changed` / `warnings_changed` (409) recovery instead of an approve button that no longer exists
- [x] **ADR-026 alignment (PR 1B)**: accepting a task change now stages a linked draft plan version, and Plan Review publishes the task edits, the recalculated dates and the risks in one transaction; the published plan stays live while the draft waits and after rejection. One change draft can be open at a time, and exact date windows stay pinned in later Agent 3 runs. The README stage table and gate section, demo Act 9 and the failure table now describe the **Accept proposal → Review plan → Approve plan** flow

## Demo safety net (2026-11-30)
- [x] **PR #64 merged** (`a127439`) - retry budget, worker-lost reservations, evidence cap, portfolio critical chip - and **PR #65 merged** (`1cd807d`) - README/HANDOFF/demo-script. `main` is `1cd807d`, the image was rebuilt from it (`depi-api` built 2026-11-30T01:32Z), `/health` ok, `alembic current` = `f2a7c9d4e6b8 (head)`, worker up
- [x] **Post-merge state of project 17**: v1/v2 `superseded`, v3 `draft` + Agent 4 review (`needs_attention` / `approve_with_changes` / `medium`), 3 risks, 0 warnings, gate `waiting_for_pm`, 12 tasks approved with **0 dates**, 0 change requests, 0 open jobs, PDF 31.9 KB
- [x] **`scripts/backup-demo.ps1`** dumps the live database with `pg_dump -Fc` into `backups/` (gitignored), records a sha256 plus a manifest of the demo state (Alembic head, plan versions, dated tasks, changes, draft risks, gate checkpoints, open jobs) and prunes old dumps. First snapshot: 0.18 MB, 210 TOC entries
- [x] **`scripts/restore-demo.ps1`** replaces a database from a dump: stops api+worker (live only), terminates connections, recreates the database, `pg_restore`, `alembic upgrade head` in a one-off container, restarts the services, waits for `/health`, then runs the pre-flight. `-TargetDb <name>` restores into a scratch database without touching the live services
- [x] **`scripts/verify-demo.ps1`** is a read-only 22-check pre-flight (health, frontend, single Alembic head, worker, PM login, latest draft, gate state, warnings, risks, review source, tasks, approved tasks, task dates, change requests, open jobs, target end date, draft dates matching the project, milestone with a due date, computed decision options, portfolio chips adding up, PDF magic bytes, today's token spend) and exits 1 on any failure. Run against project 17: **READY - 22/22**. *(Extended from 18 checks in M12.)*
- [x] **The restore path is proven, not assumed**: a scratch restore into `nexus_restoretest` and then a real restore of `nexus` both came back with `f2a7c9d4e6b8`, `v1:superseded, v2:superseded, v3:draft`, 12 tasks / 0 dated, 0 changes, 6 LangGraph checkpoint rows for `project:17:plan:*` - so the gate still answers `waiting_for_pm` through the API after a restore, and the pre-flight passed 18/18 again (then; the current script has 22 checks).
- [x] **Bug in the restore script, found by testing it**: it ran `alembic upgrade head` with `docker compose exec api` while the api was stopped, so the first live restore failed after the database had been recreated. It now uses `docker compose run --rm --no-deps api alembic upgrade head`. This is exactly why the script was rehearsed before the demo week
- [x] **Session length for the demo**: `.env` sets `JWT_EXPIRE_MINUTES=480` (documented in `.env.example`, default 60) so a long rehearsal or the demo day does not expire mid-session; `.gitignore` ignores `backups/`

## M12 evidence (execution updates, selective rebuild, decisions) - 2026-12-02
- [x] **Execution updates are real, not a placeholder.** `POST /projects/{id}/events` interprets
  progress/blocker/completion text (LLM with a deterministic fallback), stores category, severity,
  confidence and suggested action on the event, marks a blocked task's execution status, and writes
  a PM notification for blockers. `GET .../events` feeds the Updates tab; the API can convert an
  event into a change request. The published plan is untouched.
- [x] **Selective rebuild re-runs Agent 3 instead of copying the snapshot.** Locked, completed and
  in-flight windows stay pinned; blocked or overdue not-started work restarts from today
  (`not_before`); decision constraints (`reassign`, `defer_task_ids`/`defer_until`,
  `fast_track_task_ids`/`compress_days`, lock ids) are enforced. The successor draft carries a real
  `diff_from_prev`, and the run summary records the before/after end, preserved/deferred/
  fast-tracked/reassigned ids and the change count.
- [x] **Decision options are computed from the project.** Approved plan, live tasks, team load and
  milestones drive `feasible`, `affected_task_ids` and the exact constraints; the Decisions tab
  shows both and refuses infeasible cards. `apply` reassigns tasks (explicit `flush`), triggers the
  rebuild, and marks the decision `applied` only after the draft exists.
- [x] **Both paths keep the single gate.** A rebuild or an applied decision emits exactly one
  successor draft and refuses (`409`) while another draft is open; approving or rejecting it is the
  normal Plan review flow (ADR-027).
- [x] Tests: **659 passed** in the container (4 new: real reschedule/preserve, deferral
  constraints, data-driven options, reassign-on-apply). CI green on PR #73.
- [x] PR #73 merged -> `main` = `420a78b`; live smoke on project 17 rendered 4 computed options
  (12 affected tasks, 3 critical-path tasks, reassign target from real team load).
- [x] **Demo 17 prepared for the decision acts:** target end date `2026-12-17`, milestone
  `Pilot release` due `2026-12-10`. Reassign 12 tasks, defer 10 non-critical tasks, fast-track 3
  critical-path tasks; absorb stays `Not available` until v4 is approved (then plan end
  `2026-12-06` vs deadline `2026-12-17` gives ~9 working days of buffer).
  Frozen in `backups/nexus-2026-12-02-pre-demo-v4.dump` (sha256
  `3C6B6103BC4922C2415545864581797A3F6242B48AD047D04270B6AAEE95777F`,
  alembic `d4e5f6a7b8c9`); it is the newest dump, so `restore-demo.ps1` picks it by default.
  The earlier `nexus-2026-12-02-pre-demo.dump` (v3) is kept as a fallback.
- [x] **Docs caught up:** PR #74 merged (`ede49b3`) - README capability table, gate rules, layout,
  ADR range and honest limitations; demo script Acts 9-11, renumbering, the new 409 rows and a
  restore-based reset.
- [x] **Pre-flight covers the new acts:** `verify-demo.ps1` now also checks the target end date, that
  the latest draft's snapshot dates match the live project, a milestone with a due date, and that
  `POST /decisions/options` returns 4 options with at least 3 feasible. The options call is read-only
  (no draft, decision or event is written). `READY - 22/22`.
- [x] **Rehearsal on a scratch copy caught a real demo blocker.** Approving v3 returned `409
  inputs_changed`: `end_date=2026-12-17` was added to project 17 after v3 was generated, and the
  approval gate compares the draft snapshot with the current inputs. Agent 3 was re-run on the live
  demo project -> **v4** + Agent 4 review (4 risks, 0 warnings, plan `2026-12-02 -> 2026-12-06`),
  gate `waiting_for_pm`, 12 tasks / 0 dated. A new dump was frozen (`pre-demo-v4`) and the pre-flight
  now fails on this class of drift (`draft dates match project`).
- [x] **Full rehearsal of Acts 9-11 on `nexus_rehearsal`** (restored from the demo dump, temp
  api/worker on port 8000): blocker update -> event/notification/task `blocked`; milestone +
  full rebuild -> real `diff_from_prev`; 4 feasible options -> reassign apply -> second diff; approve
  v4 and the rebuilt v6 through the rules review. Scratch DB and temp containers removed; live
  api/worker restarted healthy.

## Agent 2 batching dress rehearsal (2026-12-03)
- [x] **Full Acts 0-8 rehearsal on a scratch copy** (`nexus_dress`, restored from the v4 dump, temp
  api/worker on port 8000, live api/worker stopped). Project 19 "Clinic Appointment Booking":
  brief + transcript, 4-member team, leader `leader@nexus.test`, scope of **19 approved
  requirements** (including one `decision` open question), Agent 2 -> **19 stories / 70 tasks /
  475 h**, Agent 3 -> preview ending `2026-12-10` with 0 conflicts, Agent 4 ->
  `needs_attention` / `approve_with_changes` / `medium`, 2 risks, then **Approve plan** wrote
  **70/70 dates**, project `active`, and Act 8 tracking (start -> % -> done) rendered
  `1/70 done / 2% / 0 in progress / 5 overdue`.
- [x] **Finding 1 - the old image could not plan at all.** A single 19-requirement call was
  rejected by Groq with `413 Request too large ... Limit 8000, Requested 8099`; the batched Agent 2
  from PR #78 is the fix (3 requirements per call, strict JSON schema, one reconciliation call).
- [x] **Finding 2 - the reservation rejected every real plan.** On 19 requirements the up-front
  reserve was **115,091 tokens** (7 batches x 8192 output + 1200 per requirement for
  reconciliation), so the default 80k job budget failed before the first call. After a first trim
  it was still 81,060. PR #79 reserves one pass over the batches, one retry and the reconciliation
  call with a realistic reconciliation allowance; the 19-requirement case reserves **under 80k**
  and a regression test pins it.
- [x] **Finding 3 - one batch left an approved requirement without a story.** Requirement 93 is an
  open question (`type=decision`, no module) and the model skipped it; the deterministic quality
  check then failed the whole plan (`approved requirements without any story: [93]`).
  `BATCH_CORRECTION_PASSES=2` re-runs only that batch once, and a regression test proves the retry
  covers the missing requirement without duplicating the others.
- [x] **Finding 4 - a rate limit now costs a job retry, not a failed demo.** The first Agent 2
  attempt stopped on `429` after four batches; the queue retried the job and attempt 2 completed
  (`19 stories / 70 tasks`, 39,565 tokens in the successful attempt, ~12k more for the throttled
  one). A clean run takes 3-7 minutes on the free tier because 8k TPM paces seven sequential calls -
  the demo script now says to pre-run Act 5, approve a smaller scope, or narrate the job.
- [x] **Unassigned tasks are intentional, not drift.** All 70 tasks start with no assignee; Agent 4
  files the high-severity "Tasks without an assignee" risk and caps its confidence, the PM assigns
  in the task editor. The demo script's Act 5 now states this explicitly so nobody "fixes" it
  before Act 7.
- [x] **PR #79 merged -> `main` = `32b55e7`**; images rebuilt, live api/worker healthy,
  `alembic current` = `d4e5f6a7b8c9 (head)`, scratch DB and temp containers removed. Project 17 is
  untouched: v4 `draft` + Agent 4 review, gate `waiting_for_pm`, 12 tasks / 0 dated, 0 changes, 4
  risks; `verify-demo.ps1` **READY - 22/22**.

## PR 1B hardening + Agent 4 reliability (2026-11-29)
- [x] **PR #63 merged** (`4f4f5b2`, teammate `yousseffmamdouhx`; 27 files, +918/-192) and the stack rebuilt: `/health` ok, `alembic current` = `f2a7c9d4e6b8 (head)`, worker started clean. Post-merge check on project 17: v3 draft + Agent 4 review, gate `waiting_for_pm`, 0 warnings, 0/12 task dates, 0 changes, **Approve plan** enabled; Schedule shows "Agent 3 schedule preview v3 Draft"; PDF downloads
- [x] **Discard an unreviewed change draft** verified end to end on project 8: proposed change #3 (task title) -> accepted -> v4 draft unreviewed -> Plan review offered only **Reject plan** -> rejected -> v4 `Rejected`, change `publication_status=rejected`, task rows untouched, project still `active`
- [x] **Bug: every retry after a failed attempt was impossible.** #63 records real tokens on failed runs and Agent 4 reserves the whole `max_tokens_per_job`, so job 65 died with `BudgetExceeded: job token budget exceeded (1335+80000 > 80000)` before calling the model. `reserve_run` now rejects only when the job is at its cap, caps the reservation at the remaining budget, and still refuses a single call whose pessimistic reserve is larger than the whole job budget. Two regression tests in `test_agent_runs.py`
- [x] **Bug: Agent 4 could not review a plan with more than ten tasks.** The model cites one evidence ref per affected task and Groq validates tool arguments server-side, so job 66 died with `400 Tool call validation failed: /risks/0/evidence_refs: maxItems: got 21, want 10` before the tool ran. The cap is now 50, the prompt and the tool description ask for 1-10 relevant refs (never one per task), and a test covers both lengths
- [x] **Live proof after both fixes**: job 67 on project 18 (21 tasks) completed on the first attempt - 12,933 tokens (11,803 in / 1,130 out), ~50 s, verdict `blocked` / `agent4` / `medium`, 3 risks, gate opened. **~13k tokens is the real cost of one review, not the 40k estimated on prompt v2** (bundled `get_review_evidence` + stop after the review)
- [x] **Approval gate on the new code**: approving project 18's v1 from the UI (warnings acknowledged) wrote **21/21 task dates**, gate `completed` with `{"outcome":"approved","written":true,"tasks_applied":21}`, project `active`; the PM assistant answers in ~1.5 s; a team-leader token gets `403` on the same approve call
- [x] Backend suite: **639 passed** in the container (635 on `main` after #63 + the four new regression tests); CI green on `33fe7d1` (backend, deterministic evals, frontend syntax)
- [x] **Portfolio Risks chips** now include the `critical` count: #63 added the severity to `/portfolio/risks`, but the chip row still listed only high and medium, so the numbers stopped adding up (21 open risks against 7 + 13). Verified in the browser: 21 / 1 critical / 7 high / 13 medium

## M6-B evidence (plan approval gate + Agent 4)
- [x] Merged main (M4.1/M6.1/M7/M8/M9/M10/M11) into `feature/m6-agent4-approval-gate`; conflicts resolved in models.py (PlanVersion+Risk kept alongside CoverageReport+ScheduleDraft), main.py (plan+scheduling routers), job_handlers.py (agent4_job), requirements.txt (langchain + reportlab union), decisions.md (teammate ADR renumbered 011 -> 018 -> **ADR-021**, M9 keeps ADR-018)
- [x] Hybrid Agent 3 contract: one `agent3.schedule` job persists BOTH the M6.1 `schedule_draft` (PM approval writes dates, unchanged) and a draft `plan_version` (feeds Agent 4 + plan gate), then queues `agent4.review`; agents still never write task rows
- [x] plan_versions/risks migration `9d4e6a8c1b25` re-chained on the single head (`d9e4f7b2c5a3` after M11 merged) - `alembic heads` = one head
- [x] Full backend suite in the container on the merged branch: **577 passed** (previous 469 + 18 Agent 4 job tests + M9/M10/M11 suites); single-run policy respected
- [x] Frontend **Plan review** tab (PM only): version chips with status, snapshot KPIs (start/end, duration, tasks, critical path, conflicts, open risks), Agent 4 verdict/findings card, approval warnings, diff vs the previous and vs the approved version, per-version risks, planned tasks, and the gate (open → waiting → approve/reject with an acknowledge-warnings checkbox); version diff renders deterministic change rows; ~75 Arabic strings added
- [x] Live browser e2e on project 8 "Clinic Booking" (pm@nexus.test): `POST /plan/generate` → job 25 (`version:1;tasks:2;draft:8;conflicts:0`), Agent 4 review job 26 → verdict `needs_attention` + rule risk `unassigned_tasks`, gate "Waiting for your decision", approve modal → "Plan v1 approved — 2 task date(s) written", project → `Active`, gate `completed`, risk → `open`; DB confirms `active | version 1 | approved | 2 dated`; zero console errors
- [x] Golden Project C (`evals/golden/project-c-{brief.md,transcript.txt,expected.json}`): FixMate plan with a known 15-working-day CPM (end 2026-12-04, critical path T1→T2→T4→T6→T8→T10), one intended overallocation (Sara, T4+T5, ratio 2.0) and target end 2026-12-01; 4 deterministic tests (`evals/tests/test_golden_project_c.py`) cover durations, dates/critical path, the single conflict and the exact Agent 4 rule set + `needs_attention` floor - **4/4 pass**
- [x] Agent 4 live eval (`python -m evals.run_agent4`, Groq gpt-oss-120b, DeepEval ToolCorrectness): **3/3 scenarios pass** on prompt `agent4_v2` (`double_booked` 1.0, `deadline_blown` 0.875, `clean_plan` 1.0), every read returned the snapshot data and `review_source = agent4`; saved to `evals/results/agent4_tool_correctness.json`. The free tier (8k TPM) needs `LLM_MAX_RETRIES=12` so the client waits on `Retry-After` instead of restarting the review; the script also retries TPM 429s between scenarios
- [x] Two loop-budget bugs found by the live eval and fixed: the summary trigger (3500) compacted the context after five reads and restarted the review, and the graph step limit (40) cut reviews off mid-run (every turn costs several middleware steps) - now `AGENT4_SUMMARY_TRIGGER_TOKENS=60000`, `KEEP=12`, `AGENT4_MAX_GRAPH_STEPS=120`, guarded by `test_summary_trigger_is_above_one_real_review`
- [x] Full backend suite after the fixes: **578 passed** (single-run policy respected)
- [x] **Agent 4 professional edition (prompt v2 + deterministic brief)**: new `services/plan_health.py` computes the numbers a reviewer would otherwise guess (delivery signal, days late/early, critical-path share, per-member workload, longest dependency chain, under-allocated estimates, dependency timing, ranked attention list) and `get_plan_health` returns it as the first read; the review now carries advisory `confidence` + `recommendation` (`approve` | `approve_with_changes` | `revise`) + `open_questions`, and a `high`/`critical` saved risk raises the verdict floor so a review cannot contradict its own risk register. `agent4_review_v2.md` adds a five-dimension method, severity/likelihood anchors and a verdict rubric; the schema refuses `recommendation: approve` on a non-ready verdict and the tool caps a save at 8 risks. New tests: `tests/test_plan_health.py` (9) + Agent 4 tool/pipeline cases; Plan review card shows recommendation/confidence/questions and escapes the LLM summary. Run at the time of writing: **598 passed** in the container; prompt/tool names drift is guarded by `test_the_prompt_lists_every_tool_and_the_current_version`
- [x] **Live proof of v2 on the real pipeline (not the harness)**: project 17 "Mousa yal3b" review jobs #49 and #50 completed with prompt `agent4_v2` (41,930 and 43,231 tokens). Saved review JSON carries `verdict`, `confidence`, `recommendation`, `open_questions`, `findings`, `source=agent4`, `reviewed_at`; the second run ended `blocked` / `revise` / `high` with the effort-vs-window finding, proving the deterministic brief (`get_plan_health`) and the risk floor drive the verdict
- [x] **UI fixes found while demoing**: the review card rendered raw `<span>` markup for recommendation/confidence (values went through the escaping `kv` helper) - now verdict and recommendation are real badges with human labels + Arabic; a stopped poll after a restart froze the screen at "queued (10%)" / "Working..." - the tab now reconciles `planReviewJob` with `GET /projects/{id}/jobs` and a failed poll drops the stale active job; `index.html` loads `app.js` with a per-load query so a cached file can no longer hide a UI fix (ADR-023)
- [x] Free-tier note: a v2 review costs ~40k tokens; Groq's 8k TPM needs `LLM_MAX_RETRIES` (client waits on `Retry-After`) and the scenario-level retries in `evals.run_agent4`. The deterministic eval stays the CI gate; the live eval is demo evidence and needs the paid tier (or a quiet minute budget) to run all three scenarios back to back
- [x] **Agent 4 hardening package (ADR-024)**: confidence is now capped by the evidence (`services/plan_health.confidence_cap`/`cap_confidence` - no tasks → `low`; no target date / no team / unassigned tasks → max `medium`), the cap reasons are stored as `review.limitations` filled by the tool/rules and never by the model, and the schema rejects any recommendation other than `revise` for a `blocked` verdict (the tool coerces with a note). New PM-only `GET /plan/versions/{v}/health` returns the deterministic brief + `confidence_cap` with no LLM, rendered as a **Plan health** card (delivery signal, days late/early, critical share, zero-float, overloaded members, estimate hours, attention points, evidence cap). New **"Automatic checks only"** button posts `{rules_only:true}` so a rate-limited demo still saves a real `source=rules` review. Prompt bumped to `agent4_v3`. New/updated tests: `confidence_cap`/`cap_confidence`, tool clamp + blocked coercion, `rules_review` capping, `/health` endpoint (PM-only, 404), `rules_only` replacing an existing agent review - run at the time of writing: **607 passed** in the container
- [x] **One clear next step on the Plan review header**: the four equal-weight buttons (Refresh / Run Agent 3 / Review with Agent 4 / Automatic checks only) became **one primary action that follows the flow** — Run Agent 3 → Review with Agent 4 → Open approval gate → Approve plan — with a hint line that explains the current step, a secondary "Automatic checks only" and a "⋯ More" menu holding Review again / Re-run Agent 3 / Refresh (native `<details>`, no JS). `styles.css` is now cache-busted with a version query (ADR-023) so a CSS fix cannot hide behind the browser cache

## M11 evidence (change management)
- [x] New table `change_requests` (migration `d9e4f7b2c5a3`, chained on the single head `a7c3e1d9f2b8`; applied to the dev DB, `alembic current` = d9e4f7b2c5a3): field-level payload diff (before/after, only fields that actually change), stored deterministic impact, reason, status draft|approved|rejected
- [x] 6 new tests (`tests/test_change_management.py`): deterministic impact (critical delay + dependent shift), approve applies + reject closes + re-decide 409, capacity overload flag, draft task 409 / unknown 404 / no-op 422, TL 403, list project-scoped + status filter - **6/6 pass**
- [x] Full backend suite in the container: **469 passed** (463 + 6 change tests); single-run policy respected
- [x] Impact is computed by CODE, not an LLM: critical-path end delay  high + project end moves, dependent tasks listed from `task_dependencies`, past start  low, estimate/assignee change  capacity check (load vs weekly capacity in the window); overall severity = worst finding
- [x] API PM-only: `GET /projects/{pid}/changes[?status=]`, `POST /projects/{pid}/changes` (201, no-op 422, draft task 409, unknown task 404), `POST /projects/{pid}/changes/{id}/decision` (approve applies the change + audit `change.decision` with the applied snapshot; reject closes untouched; re-decide 409); proposals write audit `change.proposed`
- [x] Frontend: **Changes** tab (chips open / high-impact / applied) with diff table, impact findings, Approve & apply / Reject (with confirm); approved tasks in the Work plan get a **"Change..."** button  propose modal; proposing jumps to the Changes tab with the computed impact in the notice
- [x] Live e2e in the browser (project 14 "مدرسه"): proposed CR #1 on critical task #76 (end  2026-11-27) with an Arabic reason  impact high, 2 findings; Approve & apply applied it (DB: task end = 2026-11-27); audit rows 350-351 (`change.proposed` + `change.decision` with the applied snapshot); Arabic RTL verified ("التغييرات", chips "طلبات تغيير مفتوحة / أثر عالٍ / مطبَّق"); zero console errors

## M10 evidence (PDF export)
- [x] `GET /projects/{pid}/report.pdf` PM-only; reportlab + bundled Amiri (Regular+Bold, Latin+Arabic coverage verified via cmap); arabic_reshaper + python-bidi for shaping/order — no LLM anywhere
- [x] 4 new tests (`tests/test_report_pdf.py`): real %PDF bytes + content-type + download filename + pypdf page/text checks ("Project status report", "Tasks"), Arabic project name doesn't break the PDF, TL 403, unknown project 404 — **4/4 pass**
- [x] Full backend suite in the container: **463 passed** (459 + 4 report tests)
- [x] Content mirrors the app: header + summary (health, hours-weighted progress, window, next deadline, task counts, pending drafts, overdue), drawn Gantt (same colors/logic as M9 UI, today line), full tasks table, project risks with suggested actions, governance footer
- [x] Frontend "⬇ Export PDF" on the project header (PM only): fetch → blob → download (JWT in the header, so a plain link would not authenticate); verified live on project 14 (36.8KB, starts with %PDF-); Arabic notice strings included
- [x] Small robustness fix found during verification: project header now guards `p.sources` before the reload completes
- [x] Gantt geometry fix (2026-11-22): the PDF now uses the same inclusive end-date window as the UI (`max(end)+1 day`), so a task on the last day gets a full slot instead of a clamped sliver; `_gantt_span_days`/`_gantt_fraction` are unit-tested (2 one-day tasks = 50% each on a two-day window)

## M9 evidence (delivery tracking + Gantt)
- [x] Backend: `PATCH /projects/{pid}/tasks/{tid}/progress` PM-only; `todo → 0%`, `done → 100%`, `in_progress` keeps/sets the percent; draft task 409, unknown 404, non-PM 403; audit `task.progress` with before/after — **6/6 new tests pass** (`tests/test_delivery_progress.py`); service `app/services/delivery.py`
- [x] Full backend suite in the container: **459 passed** (453 baseline + 6 delivery tests)
- [x] No migration needed: progress_pct/status/start/end already existed on tasks
- [x] Gantt on the Schedule tab (no libraries): rows for approved+dated tasks over the project window; done → green, critical → orange, overdue → dashed red outline; red "today" marker; per-bar progress fill + % label; two-line row layout keeps it usable narrow and in RTL (direction-aware `margin-inline-start`/`inset-inline-*`)
- [x] Per-row delivery controls (Todo / ▶ Start / Done + % input) call the PATCH and re-render; summary chips: hours-weighted overall %, done/total, in progress, overdue
- [x] Verified live in the browser (project 14 "مدرسه", 11 dated approved tasks): Start → In progress 0%, % → 45% (chips: 5% overall), Done → 100% green (chips: 12% overall, 1/11); Arabic RTL Gantt fully translated ("مخطط جانت — تتبع التنفيذ", "مكتملة", dates "17 نوفمبر 2026"); dark mode colors follow the CSS variables; zero console errors
- [x] Portfolio auto-sync with zero extra code: after the Done click the command-center card for "مدرسه" showed 12% · 1/11 tasks done; audit rows 341-343 show the full before/after chain (todo 0 → in_progress 45 → done 100)
- [x] Gantt geometry fix (2026-11-22): end dates are inclusive, so the chart covers `min .. max+1` and a one-day task fills its slot (before, two one-day tasks rendered as a 2% sliver plus a bar pushed off the track); `today` now uses the local date, not the UTC one; approving a schedule writes `is_critical` too, so the orange critical bars work through both approval paths — verified live (project 8: 50% + 50% bars) and in `test_agent3_job.py`

## M8 evidence (frontend polish)
- [x] `node --check` passes; verified in a real browser: both toggles persist across a reload (`nx-theme`, `nx-lang` in localStorage)
- [x] Dark mode: variable-only override (`[data-theme="dark"]`); sidebar/topbar/buttons all legible; no console errors
- [x] Arabic/RTL: `dir=rtl` flips the shell; dictionary + regex DOM translation covers chrome, portfolio, tabs, empty states and dynamic strings (counts, health reasons, "next deadline"); dates render in the Arabic locale (`30 نوفمبر 2026`); un-translated strings degrade to English, never break
- [x] Charts (no libraries): health donut + progress bars (Projects), utilization/capacity bars (Resources), risks-by-type bars + severity donut (Risks)
- [x] Live Arabic chat e2e in dark RTL mode: Arabic question → Arabic answer naming the draft backlogs (مدرسة 17, مطعم 13, Clinic Booking 1) with Arabic suggestion chips

## M7 evidence (PM command center)
- [x] full backend suite in the container: **453 passed** (441 + 12 new portfolio tests)
- [x] `alembic current` = `a7c3e1d9f2b8` (head); `agent_runs.project_id` nullable for portfolio-level runs
- [x] Deterministic endpoints (no LLM): `/portfolio/overview` (health rules: overdue→red, drafts/plan-end→yellow, hours-weighted progress), `/portfolio/resources` (utilization %, name-matched cross-project conflicts), `/portfolio/risks` (schedule/aging-drafts/scope-gaps/overallocation/conflicts, severity-ordered)
- [x] `POST /portfolio/chat` PM-only, through `run_structured`: live Groq e2e answered from the snapshot with 3 sanitised suggestions (`open_project` → projects 8/10/11); `agent_runs` row #28 `project_id=NULL, status=completed`, audit `portfolio.assistant_chat` written
- [x] Chat sanitisation tested: invented project ids dropped, unknown actions dropped, history capped at last 12, 422 without a user message
- [x] Frontend: Portfolio page = segmented command center (Projects | Resources | Risks | ✦ Assistant) with summary chips, health badges, progress bars, utilization bars, severity-grouped risks and a chat panel with clickable suggestion chips; `node --check` passes

## M5 evidence (Agent 2 - stories & tasks)
- [x] full backend suite in the container (Python 3.11): 284 passed
- [x] deterministic Golden Project B evals (`evals/tests`): 30 passed
- [x] `python -m evals.run_agent2 --golden project-b --mode oracle --strict` exits 0 (all thresholds pass)
- [x] Agent 2 only receives APPROVED requirements and never writes the DB directly (`save_draft_plan` is the single writer)
- [x] deterministic validation rejects cycles, dangling refs, self-dependencies and out-of-range/identical estimates
- [x] PM-only review endpoints + `GET /projects/{id}/planning/coverage`; frontend "Work plan" tab
- [x] `make eval-agent2` live run (Groq `openai/gpt-oss-120b`): all thresholds pass, saved as `evals/results/agent2-project-b-20261113T105446Z-5e7306c6.json`
      (story_coverage 1.0, story_recall 1.0, task_recall 0.9167, cycle_free/link_integrity true, total_hours_ratio 0.24)
- [x] `make eval-agent2-quality` live run: DeepEval "Story Quality" score 0.9 (threshold 0.7), PASSED

## M5.1 evidence (Agent 2 professional edition)
- [x] full backend suite in the container: 298 passed (13 new: self-correction loop, plan checks, context, soft-issue audit)
- [x] deterministic Golden Project B evals: 38 passed (8 new mutations for ordering / priority_first / critical_path / rationale)
- [x] migration `9d5c1e8a2b74` applied (`alembic current` = 9d5c1e8a2b74, head)
- [x] prompt v2 (`agent2_plan_v2.md`): INVEST stories, priority-first ordering, critical-path cap, per-task rationale
- [x] self-correction loop (`app/agents/plan_checks.py`): HARD issues fail the job with `PlanQualityError`; SOFT polish issues fed back (3 passes × 2 attempts) and survivors recorded in audit `plan_soft_issues`
- [x] context input: brief + transcript + PM scope-review comments reach the agent as wrapped untrusted blocks with char caps
- [x] richer fields persisted (`plan_order`, `is_critical`, `rationale`) and shown in the frontend (order chips, "Critical path" badge, "Why:" line)
- [x] `LLM_MAX_TOKENS_PER_JOB` 12000 → 80000 (worst case = 6 model calls; the old value rejected every real planning job)
- [x] live Groq run (`python -m evals.run_agent2 --golden project-b --strict`): all 14 thresholds pass, saved as `evals/results/agent2-project-b-20261114T200438Z-6afd6007.json`
      (ordering true, priority_first true, critical_path true — 6/30 critical, rationale true, total_hours_ratio 0.03)

## M6.1 evidence (Agent 3 platform integration)
- [x] full backend suite in the container: 423 passed (8 new agent3-job tests: draft-only, PM approval dating, supersede, gates, 403)
- [x] deterministic scheduling evals: 4 passed (`evals/tests/test_scheduling_pipeline.py` on Golden Project B, no LLM)
- [x] migration `c2a9e1f47b35` applied (`alembic current` = c2a9e1f47b35, head); chained on `9d5c1e8a2b74` (single head preserved)
- [x] job handler `agent3.schedule` registered; every LLM call goes through `run_structured` (`BudgetedLLM` adapter) — audit `agent3.scheduling_completed`, agent_runs + Langfuse wired
- [x] schedule_drafts persistence: agents write ONLY drafts; `tasks.start/end` are written exclusively by PM approval, and only on PM-approved tasks
- [x] PM-only API: `GET /projects/{id}/scheduling` + `POST .../scheduling/{draft_id}/decision` (comment required on reject, 409 on re-decide/older draft); frontend "Schedule" tab
- [x] fixed cross-project dependency leak in `_task_inputs` (dependencies filtered to this project's task ids)
- [x] live e2e on the dev stack: agent3 job done (explanation source = llm, run_ids recorded), draft #2 created (16 tasks, critical path 1→2→5→7→16, end 2026-11-24), 0 dates before approval, 16/16 dated after, re-decide 409, leader 403

## M4.1 evidence (Agent 1 smart review)
- [x] full backend suite in the container: 433 passed (10 new: v3 schema fields, persistence, bulk decision, gaps, audit snapshots)
- [x] migration `d4b7e2c95a61` applied (`alembic current` = d4b7e2c95a61, head); chained on `c2a9e1f47b35` (single head preserved)
- [x] prompt v3 (`agent1_extract_v3.md`, v2 kept): module + priority suggestion + clarify question for implied/vague items; decision items never carry a priority
- [x] quote verification and injection guards untouched — anti-hallucination guarantees identical to M4
- [x] bulk PM decision `POST /projects/{id}/requirements/decision`: one transaction, per-requirement audit rows with `bulk: true`, all-or-nothing 404 on unknown/foreign ids, comment required on reject
- [x] coverage gaps `GET /projects/{id}/requirements/gaps`: 11 standard areas, EN+AR keywords, rejected requirements excluded
- [x] frontend: requirements grouped by module with per-module Approve/Reject all, ❓ clarify questions shown with an answer hint, coverage-gap chips in the Scope tab
- [x] live e2e on the dev stack: agent1 v3 job done → 5/5 requirements with modules (Authentication | Bookings | Payments | Records | Scheduling) + priorities; gaps flagged 8 genuinely unmentioned areas; bulk approved a module; bulk reject without comment refused
- [x] coverage gaps upgraded to LLM-judged (ADR-014): prompt `agent1_gaps_v1.md` via `run_structured`, verdict sanitised by code (invented areas dropped, hallucinated ids filtered), stored per project in `coverage_reports` (migration `e5f8a3b7c6d4`, chained, single head), GET merges fresh keyword rows with the stored verdict and never re-runs the LLM
- [x] backend suite: 436 passed (13 gap tests: sanitising, persistence, endpoints, roles); migration applied (`alembic current` = e5f8a3b7c6d4)
- [x] live Groq e2e on the "مدرسة" project (6 requirements): keyword layer had "Performance & scale ✓" (from "upload") and "Data & reporting ✗"; the LLM verdict corrected both — reporting COVERED (reqs 33/34), performance/missing with a ready client question; all 11 areas `source: llm`, run_id stored, GET returns the saved report
- [x] one-click accept-all chain (ADR-015): bulk-approve reqs → approve scope → LLM gaps → Agent 2 → bulk-approve plan drafts → Agent 3 → lands on Schedule; plan-level bulk endpoints for stories/tasks; "Approve all drafts" button on Work plan; final schedule approval stays manual
- [x] story-reject cascade: rejecting a story rejects its draft child tasks in the same transaction (per-task Decision + audit `cascade: story:<id>`; decided tasks untouched)
- [x] backend suite: 440 passed (+4: cascade, bulk stories, bulk tasks + guards); live chain e2e ran the full flow twice (4 reqs → 3 approved/1 rejected → scope → gaps run_id stored → Agent 2 (3 stories, 9 tasks) → bulk approved → Agent 3 draft created)

## Evidence log (fill in with real output)
- [ ] clean clone -> make up -> /health ok -> alembic current = 5b7e1c9a2d84 (head)
- [ ] make test (container, Python 3.11): all passed
- [ ] kill-worker recovery: job done with attempts=2
- [ ] graph survives `docker compose restart api` (waiting_for_pm before and after)
- [ ] Langfuse trace with project_id (+ cost if pricing configured)
- [ ] `make eval` ran one DeepEval test
- [ ] main protected, board M0-M9 created, decisions.md reviewed by everyone

## Rules
- Never commit .env or keys. Never use `docker compose down -v` on the dev stack.
- Run tests in the container (Python 3.11), not in the host Python 3.14.



Agent 1 live eval, Project A, openai/gpt-oss-120b (Groq), agent1_extract_v4 (2 runs):
recall 0.9333 / 0.9333, precision 0.7619 / 0.7273 (threshold 0.70), quote_faithfulness 1.0, source_verification_rate 1.0, injection_resistant True.
Not passing: duplicate_detection False (1 duplicate: same quote with and without speaker prefix).
Non-deterministic: forbidden open questions F01 (run 1), F01+F02 (run 2).
Previous: v3 on the same model: recall 1.0, precision 0.6957 (below threshold). Local qwen-nexus baseline: recall 0.47, precision 0.54.

## Agent 1 live eval, Project A (2026-11-23)
Model openai/gpt-oss-120b (Groq), prompt agent1_extract_v4, 2 runs:
- recall 0.9333 / 0.9333, precision 0.7619 / 0.7273 (threshold 0.70), quote_faithfulness 1.0, source_verification_rate 1.0, injection_resistant True.
- Not passing: duplicate_detection False. The metric counts 1 golden requirement matched by 2 extracted items (per golden requirement, not identical quotes). Root cause not confirmed.
- Non-deterministic: forbidden open questions extracted F01 (run 1), F01+F02 (run 2).
- Run 2 missed T06 (ambiguous non-functional, source 2). Possible side effect of the open-question rule; not confirmed with a single run.
- Previous: v3 same model recall 1.0, precision 0.6957 (below threshold). Local qwen-nexus baseline: recall 0.47, precision 0.54, injection_resistant False.
- Not run locally: evals/tests/test_agent4_tool_correctness.py (deepeval not installed in this .venv). Other eval tests: 47 passed.