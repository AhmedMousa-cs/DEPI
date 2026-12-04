# Unified Orchestrator: Design (Step 4, draft for approval)

Status: draft. No implementation yet.
Basis: repository-checked design draft. Items that remain uncertain are listed under Open questions with the reason they need a decision or implementation-time verification.

## 1. Summary

- One graph, `graph_version = "orchestrator-1"`, thread `project:{id}`.
- It runs in the worker inside one `orchestrator.run` job per project.
- Two graph gates use `interrupt()`: scope and plan; Agent 2 also has its existing PM review of stories/tasks before scheduling.
- While parked, the job is `waiting_for_pm`.
- The database is the source of truth. Graph state holds only ids and execution position.
- Agents are not rewritten. Job handler bodies become reusable `run_*` functions.

## 2. Nodes and edges

```
START -> route_entry
route_entry -> extraction | scope_open | planning | planning_review | scheduling | risk | plan_open

extraction -> scope_open -> scope_wait [interrupt] -> planning -> planning_review -> scheduling -> risk -> plan_open -> plan_wait [interrupt]
plan_wait --approved--> finalize -> END
plan_wait --rejected--> END (outcome = plan_rejected)
```

After Agent 2, PMs review/approve/reject stories and tasks through the existing planning APIs. This is a required review step between Agent 2 and Agent 3; it is not currently a LangGraph interrupt. `planning_review` must wait for approved task inputs (or fail clearly if no usable tasks remain). In rebuild mode, `route_entry` picks the first stale stage. Whether extraction changed requirements must be determined from persisted draft/run results, not guessed from graph state.

| Node | Reuses | Required change |
|---|---|---|
| route_entry | project status, stale markers | new |
| extraction | `agent1_job` logic, `save_draft_requirements` | extract a reusable stage; suppress its current best-effort scope-gate opening and coverage-gap side effect as appropriate |
| scope_open | `scope_gate` rules and counts | must tolerate replay |
| scope_wait | `DbScopeWriter` result | read-only check after resume |
| planning | `agent2_job` logic, `save_draft_plan` | `run_planning(...)` |
| planning_review | `api/planning.py` PM decisions | park the orchestrator job as `waiting_for_pm`; resume only when existing review rules report usable approved tasks |
| scheduling | `agent3_job` logic, `create_draft_version` | extract reusable stage; suppress current automatic Agent 4 job enqueue; add an idempotency key if adopted |
| risk | `agent4_job` logic, `save_review` | extract reusable stage; suppress current best-effort separate plan-gate opening |
| plan_open | `plan_gate`, `approval_blockers` | must tolerate replay |
| plan_wait | `approve_plan` / `reject_plan` result | read-only check after resume |
| finalize | state written by `approve_plan` (project `active`) | resolve stale markers |

Existing handlers must keep current behavior through wrappers. Today Agent 1 opens the scope gate after saving drafts, Agent 3 enqueues Agent 4 after saving the draft, and Agent 4 opens the separate plan gate; these side effects need explicit controls when stages run inside the unified graph.

## 3. State

| Field | Meaning |
|---|---|
| graph_version | proposed `orchestrator-1` (current spike is `spike-1`) |
| project_id | project |
| run_id | stable id of this orchestration, kept across retry jobs |
| mode | `initial` or `rebuild` |
| start_stage | entry stage |
| stage | current position |
| cycle | increments per new run on the same thread |
| plan_version_id | draft produced by scheduling |
| gate_id | `{run_id}:{cycle}:{scope or plan}` |
| stale_marker_max_id | newest marker this run covers |
| outcome | `approved`, `plan_rejected`, or empty |

No requirement, task, or risk content goes into state. The job id is passed through runtime config.

## 4. Interrupts and idempotency

`interrupt()` sits at the scope and plan PM gates. On resume the whole node runs again, so these nodes do nothing before the interrupt except build the payload from state. Current `ScopeGate` and `PlanGate` each use separate graphs and checkpoint threads; current scope approval writes through `DbScopeWriter`, while plan approval/rejection calls `plan_approval` through `DbPlanWriter`. The proposed unified graph must not accidentally reuse these independent checkpoint threads as its resume cursor. Gate business rules and audit behavior still need to be reused. Agent 2's per-item PM decisions remain endpoint-driven, between Agent 2 and Agent 3.

A crash can also happen after a node commits to the database but before its checkpoint is written. Every node must therefore be safe to replay.

| Node | Replay behavior |
|---|---|
| extraction | Preserve protected rows; only reopen scope approval if persisted requirements changed. Keep an active project active while its existing approved plan remains published. |
| scope_open | Already open or already approved counts as success. |
| planning | `save_draft_plan` tracks skipped protected rows; verify replay behavior for approved/rejected/locked items before relying on it. PM review remains a separate step. |
| scheduling | **Main risk.** A second run hits the one-draft constraint. |
| risk | Agent 4 reviews a draft version and stores its review; replay/replacement behavior needs confirmation in the service. |
| plan_open | Already open or already decided counts as success. |
| finalize | Marker resolution is a conditional update. |

Fix for scheduling: add a nullable unique `plan_versions.origin_key`, value `orch:{run_id}:{cycle}:scheduling`, written in the same transaction as the draft. If a version with that key exists, the node adopts it without calling the agent. Any other open draft is a permanent error, `draft_pending`.

## 5. Jobs: park, resume, retry, recovery

**Current implementation check (verified).** `JobContext` exposes only `heartbeat()` and `check_deadline()`. `process_one()` treats any normal handler return as `done`; it has no parked result or transition to `waiting_for_pm`. `waiting_for_pm` exists in the job status vocabulary, but `claim_next_job()` claims only `queued` and `recover_stale()` considers only `running`. The worker initializes the Postgres checkpointer and registers the four agent handlers. Parking/resuming therefore requires new job lifecycle support; it is not provided today.

**Proposed park.** `graph.invoke` returns an interrupt after checkpointing; the handler must report a parked outcome and the worker must atomically settle the job as `waiting_for_pm`, without marking it done. `JobContext`/handler result contract needs explicit support.

**Resume.** A PM endpoint records the decision and requeues the same orchestrator job. The worker checks the persisted decision before resuming the graph with `Command(resume=...)`; it must never trust a resume payload alone. Make the decision write and job transition one database transaction where possible. Also add recovery for the crash window: if the decision is durable but the job is still `waiting_for_pm`, a worker reconciliation scan requeues it; if it is queued but the checkpoint has not resumed, the worker reads the decision and resumes. Resume remains idempotent against the saved checkpoint.

| Failure | Behavior |
|---|---|
| Crash during a stage | `recover_stale` requeues; the graph continues from the last checkpoint. |
| Crash after interrupt, before park | Requeued; worker sees a pending interrupt with no DB decision and parks again. |
| Crash after decision persistence or requeue | Reconciliation finds a decided gate with a waiting job and requeues it; the worker confirms the database decision before resume. A duplicate resume must be harmless. |
| Transient error | Existing backoff and `job_max_retries`. |
| Retries exhausted or permanent error | Job `failed`; checkpoint kept; PM can retry. |
| Waiting for PM for days | Current recovery ignores it because it queries only `running`; there is no job timeout sweep for waiting jobs in this code. Preserve that behavior. |

**Timeout.** Retry budget and timeout apply per stage. Each stage receives a fresh `job_timeout_seconds` deadline and its own retry counter; heartbeat updates continue during execution so the 120-second stale threshold does not recover a live worker. Parking for PM review consumes no stage execution time and is excluded from stale recovery.

**Attempts.** Preserve exponential backoff and `job_max_retries`, but track attempts per stage. Advancing to a new stage starts that stage's retry budget without erasing prior stage history.

**Concurrency.** Keep the per-thread process lock plus PostgreSQL advisory lock from Step 1. Starting a run is refused while an agent or rebuild job is active. Manual agent jobs are refused while an orchestrator job is active.

## 6. Existing checkpoints and old threads

| Thread | Handling |
|---|---|
| Spike `project:{id}` | Collides with the proposed unified thread id. Add a rename script that preserves all checkpoint records under a legacy id and is idempotent. Run it only against the test database during implementation; ask the user before running it against any other database. |
| `project:{id}:scope` | Existing separate scope-gate checkpoint. Keep as evidence; new graph must not resume it. |
| `project:{id}:plan:{version}` | Existing per-version plan-gate checkpoint. Keep as evidence; new graph must not resume it. |

The spike already owns `project:{id}`, the proposed unified thread id. Inspect the installed PostgresSaver schema to implement the rename without deleting records; exercise the script against the test database only. Never run it against another database without user approval.

Proposed entry points for projects already in flight, subject to verifying the persisted gate/draft/review records as well as `Project.status`:

| Project status | Entry |
|---|---|
| setup | extraction |
| scope_review | scope_open |
| planning | planning, only if scope is approved |
| plan_review | risk if no review exists, otherwise plan_open |
| active | rebuild only |
| closed | refused |

A `plan_review` project with a legacy draft adopts that draft into `plan_version_id`.

## 7. Rebuild from the first stale stage

Order: extraction, planning, scheduling, risk.

The legacy `route_stage_invalidation()` and `execute_selective_rebuild()` remain available for the existing selective-rebuild UI and decision flow. The unified path is separate: `POST /projects/{id}/orchestrator/rebuild` takes the earliest unresolved marker in `extraction -> planning -> scheduling -> risk` order and captures the maximum open marker id as its high-water mark. It requires an active/planning project with an approved plan, no open draft, and no active job. Rebuilds starting at risk copy the approved snapshot into an idempotent draft before Agent 4 review; later approval remains the only publication path. A second open draft is refused, and markers are resolved only after approval, limited to the captured high-water id.

Active-project source uploads and execution events record markers but never trigger a rebuild automatically. Execution sources are included in extraction rebuilds. Scope additions invalidate extraction; delay/blocker/resource and ordinary progress events invalidate scheduling; high-severity general events invalidate risk. Accepted change requests continue to create their own Plan Review draft and do not create a second invalidation path. During rebuild scheduling, PM-locked, explicitly locked, completed, and in-flight task windows are pinned from the published snapshot (or the live task dates when available). Extraction reopens the scope gate only when persisted requirements changed; a rejected plan leaves the published approved version in place and covered markers open.

`plan_approval.approve_plan()` applies draft task windows and sets the project `active`; `reject_plan()` leaves the published approved version in place and returns the project to `active` when one exists (otherwise `planning`). Rejection ends the orchestration run. During extraction rebuild, reopen scope approval only when persisted requirements changed; keep an already-active project active while its published plan remains in force. The unified rebuild must preserve the live approved plan until publication and explicitly handle Agent 3's lock/preservation behavior, not assume the current `agent3_job` has rebuild semantics. Current `apply_decision_and_rebuild` uses `execute_selective_rebuild`; implementation must integrate without creating a second open draft.

## 8. API

These are proposed new `/projects/{id}` routes; no orchestrator API currently exists. Writes should be PM only, with project access/404 behavior aligned with the existing API. The status codes and error identifiers below are proposed contracts, not verified current responses.

| Endpoint | Success | Errors |
|---|---|---|
| `POST /orchestrator/start` | 202 | 409 `orchestrator_active`, `agent_job_active`, `draft_pending`, `project_closed`, `use_rebuild`; 422 `no_sources` |
| `GET /orchestrator` | 200: stage, job status, gate | |
| `POST /orchestrator/retry` | 202 | 409 `not_retryable` |
| `POST /orchestrator/cancel` | 200 | 409 `not_cancellable` |
| `POST /orchestrator/rebuild` | 202 | 409 `nothing_stale`, `orchestrator_active`, `draft_pending` |

All endpoints return 403 for a wrong role and 404 for an unknown project.

Existing scope and plan gate endpoints currently operate separate gate graphs, and their approval/rejection business writes are executed after resuming those graphs; they do not requeue an agent job. Repeated scope approval returns 409 `scope_already_approved`. A unified gate integration must preserve endpoint role checks, prechecks, audit writes, warning handling, and these existing response semantics while deciding how to resume the orchestration thread. Do not implement two competing gate checkpoint flows. The proposed cancel/retry endpoints and states need concrete contracts; current jobs already include `cancelled` in the status vocabulary but `process_one()` has no orchestration-specific cancel/retry path.

Scope has no reject decision: the PM decides on individual requirements and then approves.

## 9. Files to change

| File | Change |
|---|---|
| `orchestrator/state.py`, `orchestrator/graph.py` | new state and graph; spike retired |
| `orchestrator/scope_gate.py`, `plan_gate.py`, `api/scope.py`, `api/plan.py` | route decisions through the unified run while preserving existing business and audit rules; resolve whether old gate graphs remain for compatibility |
| `orchestrator/checkpoints.py` or a migration/script | handle the spike thread collision only after inspecting the installed PostgresSaver schema |
| `services/orchestrator.py` (new) | job handler, start, retry, rebuild |
| `services/jobs.py`, `job_handlers.py`, `worker.py` | park, resume, per-stage deadline, registration |
| `services/agent1_job.py` to `agent4_job.py` | extract `run_*` functions |
| `services/plan_versions.py` | idempotent draft adoption key (proposed `origin_key`) |
| `services/plan_approval.py` | preserve approval rules and coordinate decision persistence with orchestration resume using the chosen retry-safe protocol |
| `services/event_interpreter.py`, `changes.py`, `rebuild.py` | map source changes/events to markers and integrate existing selective rebuild without duplicate draft creation |
| `api/orchestrator.py` (new), `api/scope.py`, `plan.py`, `graph.py`, `main.py` | routing and compatibility |
| `db/models.py` and a migration | `stale_markers`, `origin_key` |
| tests, `docs/decisions.md` | see below; add ADR |

## 10. Tests

Mock the LLM and cover the prompt's required cases:

1. Full path through both PM gates, including any existing review step between agents; approved result has an approved `plan_version` and active project.
2. Restart with a new graph instance and the same PostgresSaver while waiting at each gate, then resume successfully.
3. Double resume, resume when the graph is not waiting, and wrong-role access (403).
4. Agent failure mid-graph followed by retry, with no duplicate rows.
5. Rebuild from each stale stage, preserving locked items and producing a new draft with a diff.
6. The whole existing suite stays green.

These are the prompt's explicit required tests. Replay/crash-window, job-recovery, API error-matrix, state-shape, thread-rename, and marker-race checks elsewhere in this design are additional proposed coverage, not items from that required list.

Required test 5 is covered by `test_rebuild_starts_at_earliest_stale_stage_and_creates_one_diff_draft` (parameterized across all four stages), `test_rebuild_chooses_the_earliest_stage_across_markers_and_blocks_second_open_draft`, and `test_unified_rebuild_pins_pm_locked_and_in_flight_windows` in `backend/tests/test_orchestrator_rebuild.py`.

## 11. Commit plan

1. `refactor(jobs): extract reusable agent stage functions`
2. `feat(db): add plan origin key and stale markers`
3. `feat(jobs): support parking and resuming jobs`
4. `feat(orchestrator): add unified graph and initial run`
5. `feat(api): add orchestrator endpoints and route gate decisions`
6. `chore(orchestrator): archive spike threads and retire spike graph`
7. `feat(orchestrator): rebuild from first stale stage`
8. `docs: record orchestrator decision`

Follow this order, one commit at a time. Each commit includes focused tests and the full existing suite must pass before committing. The checkpoint rename script may be tested only against the test database; ask before running it against any other database.

## 12. Open questions and risks

No product open questions remain from the design review. Implementation details still require verification against repository behavior and test-database results, especially the checkpoint rename schema and retry-safe recovery windows.

Risks: replaying extraction or planning repeats model cost; refactoring handlers can change existing behavior; manual PM review between Agents 2 and 3 is a required wait state; checkpoint rename depends on the installed LangGraph schema; existing selective rebuilds already create plan drafts, so marker-triggered orchestration must avoid stacking drafts. Active projects remain active during extraction rebuilds, and plan rejection must not alter the published plan.
