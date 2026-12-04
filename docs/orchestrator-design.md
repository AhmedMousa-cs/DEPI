# Unified Orchestrator: As-Built Design

Status: implemented on `feature/orchestrator`; verified against the repository and the `nexus_test` suite on 2026-12-04.

## 1. Summary

- One LangGraph workflow (`graph_version = "orchestrator-1"`) runs as a worker-owned `orchestrator.run` job on thread `project:{id}`.
- The graph sequences extraction, scope approval, planning, story/task PM review, scheduling, risk review, and plan approval. Agent stage functions are reused; agents do not publish plans.
- The database is the business source of truth. Checkpoints hold graph progress and the IDs needed to resume.
- Gate decisions are committed through the existing APIs and the same job is requeued. The worker resumes only after checking the persisted decision.
- Stale markers record work that needs attention. **They do not trigger rebuilds automatically.** A PM explicitly starts a rebuild through the orchestrator API.

## 2. Graph and stage behavior

```text
START -> route_entry -> extraction (when selected)
extraction -> scope gate (only when requirements changed, or initial run)
scope gate -> planning -> Agent 2 review -> scheduling -> risk -> plan gate -> finalize
```

`route_entry` can start at extraction, planning, scheduling, or risk for a rebuild. An extraction rebuild compares persisted requirements before and after extraction; it opens the scope gate only if they changed. Rebuild extraction includes both initial and execution-phase sources. A risk-only rebuild creates an idempotent draft from the approved snapshot before Agent 4 reviews it.

| Stage | Behavior |
|---|---|
| extraction | Reuses Agent 1 persistence; initial runs read initial sources and rebuilds also read execution sources. |
| scope gate | Uses the existing requirements approval rules. An active project keeps its approved plan while the gate is pending. |
| planning | Reuses Agent 2 persistence; PM-decided stories and tasks remain protected. |
| planning review | Parks until all story/task draft decisions are complete and at least one usable task is approved. |
| scheduling | Reuses Agent 3 and records an `origin_key` for idempotent retries. Rebuilds pin PM-locked, explicitly locked, completed, and in-flight task windows when dates exist. |
| risk | Reuses Agent 4 review and writes review data to the draft version. |
| plan gate | The existing PM approval/rejection APIs write the decision, then requeue the orchestration job. |
| finalize | Resolves only the stale markers covered by this run's high-water marker ID, and only after approval. |

## 3. State and persistence

`OrchestratorState` contains `graph_version`, project/run IDs, mode, entry/current stage, cycle, plan version ID, gate ID, stale-marker high-water ID, outcome, and the extraction/planning routing flags. It does not contain requirement, task, risk, or source content.

The existing Alembic chain adds `plan_versions.origin_key`, `stale_markers`, and job fields `current_stage`, `stage_attempts`, and `resume_payload`. The current schema migrations are `e6f7a8b9c0d1` and `e7f8a9b0c1d2`; no migration was added in the Step 7 rebuild or Step 8 documentation commits.

## 4. PM gates and recovery

The scope and plan gates use LangGraph interrupts. Agent 2's story/task review is also a persisted waiting stage. Scope and plan APIs keep their existing validation, role checks, audit behavior, and business writers. A decision is stored before the same orchestrator job is requeued; resume payloads alone are not trusted. A worker recovery scan requeues durable decisions left on `waiting_for_pm` jobs after a crash.

Each stage gets its own deadline and retry count. Worker crashes during a running stage use the existing stale-job recovery path. Jobs waiting for PM are not treated as stale running jobs. Plan rejection ends the orchestration run, leaves the published approved plan unchanged, and leaves covered stale markers open. Approval publishes the new plan and resolves the covered markers. Markers created after the run captures its high-water ID remain open.

## 5. Jobs and API

All orchestration writes require the PM role. The implemented routes are under `/projects/{id}/orchestrator`:

| Route | Behavior |
|---|---|
| `POST /start` | Enqueues the initial extraction run for an eligible setup project with a usable initial source. |
| `GET /` | Returns the latest job, current stage, gate, outcome, and run ID. |
| `POST /retry` | Requeues the latest failed orchestration job and resets its current-stage retry count. |
| `POST /cancel` | Cancels a queued or PM-waiting run; a running stage cannot be cancelled by this route. |
| `POST /rebuild` | Enqueues a rebuild from the earliest open stale stage. Requires an active/planning project with an approved plan, no open draft, and no active job. |

Manual `agent2.plan` remains disallowed on active projects. An Agent 2 stage owned by an `orchestrator.run` is allowed. Accepted change requests still stage their own Plan Review draft and do not create a competing stale-marker rebuild.

## 6. Spike API and checkpoint archive

The old `POST /projects/{id}/graph/start` and `/resume` routes return 410 `spike_graph_retired`; the read-only status route reports `retired`. The unified graph uses the same `project:{id}` thread name, so legacy spike checkpoints are moved to `project:{id}:legacy-spike` without changing their payloads or deleting evidence. The archive operation is idempotent, refuses active orchestration jobs, and fails closed on mixed graph versions or a pre-existing destination.

**The checkpoint archive tool is deliberately restricted to the `nexus_test` database. Supplying another database URL is rejected.** No other database has been archived. To archive another database, first obtain explicit approval for that target, review/adjust the tool's database guard for that exact target, make and verify a restorable database backup, confirm the installed checkpoint schema and graph versions, and ensure no orchestration job is active. Run the adapted operation against a test clone first; only then run the approved target. Do not point the current test-only tool at a non-test database.

## 7. Stale markers and rebuilds

Active-project execution-source uploads and persisted execution events add markers; they never enqueue jobs. Current event mapping is: scope additions to extraction; delay/blocker/resource and progress/completion events to scheduling; high/critical general events to risk; other event kinds default to risk. In particular, **a high-severity general event marks risk stale**, covered by `test_active_execution_event_records_stage_marker`.

The PM calls `POST /projects/{id}/orchestrator/rebuild` to start a run. The service selects the earliest unresolved marker in extraction → planning → scheduling → risk order and captures the maximum open marker ID. It refuses a second open draft. The resulting plan version is a successor to the currently approved plan and stores a diff against that approved snapshot, including when a newer draft was rejected. Risk-only rebuilds use an idempotency key and start from a copy of the approved snapshot.

During scheduling rebuilds, locked/PM-reviewed, completed, and in-flight work keeps its published task window where one is available. The currently approved plan remains the live plan until the PM approves the new draft. A rejected draft does not change that plan and does not clear stale markers. The older selective rebuild and decision-application routes remain separate; they are not automatically converted into unified graph runs.

## 8. Required tests

The prompt's required cases map to these test names:

| # | Required case | Tests |
|---|---|---|
| 1 | Full run through scope and Agent 2 PM review gates to an approved plan and active project | `test_unified_graph_parks_and_resumes_through_all_pm_reviews` (approved parameter). |
| 2 | Restart a graph instance at each waiting gate, then resume | `test_unified_graph_parks_and_resumes_through_all_pm_reviews` (fresh runner checks at scope, planning review, and plan approval). |
| 3 | Duplicate/not-waiting resume and wrong-role behavior | `test_unified_graph_parks_and_resumes_through_all_pm_reviews`, `test_approving_twice_is_refused`, `test_gate_refuses_to_open_for_non_drafts_and_resume_without_open`, `test_concurrent_resumes_consume_the_interrupt_once`, and `test_approve_without_an_open_gate_is_409`. |
| 4 | Mid-graph failure/retry without duplicate persisted rows | `test_mid_graph_agent_failure_retries_without_duplicate_agent2_rows`. |
| 5 | Rebuild from all stale stages, preserve locked items, produce one draft and a diff | `test_rebuild_starts_at_earliest_stale_stage_and_creates_one_diff_draft` (four stages), `test_rebuild_chooses_the_earliest_stage_across_markers_and_blocks_second_open_draft`, and `test_unified_rebuild_pins_pm_locked_and_in_flight_windows`. |
| 6 | Existing backend suite remains green | Full `python -m pytest -q` on `nexus_test`: 701 passed, 2 warnings. |

The source/event marker tests are `test_active_execution_source_records_extraction_marker` and `test_active_execution_event_records_stage_marker`; the latter includes the critical general-event-to-risk case. The final full backend suite on `nexus_test` passed **701 tests, 2 warnings** on 2026-12-04.

## 9. Known limitations and pre-merge checks

- There is no frontend control for starting or monitoring unified orchestration yet; `frontend/jobs.html` only explains that the spike is retired.
- Stale markers are passive records. A PM must request a rebuild; there is no event-driven automatic rebuild.
- Extraction and planning rebuilds can repeat model work. Execution sources are re-extracted with initial sources.
- Only active/planning projects with an approved plan can use the unified rebuild route. The route is PM-only.
- Existing databases must run `alembic upgrade head` before the new code uses the orchestrator persistence and job-resume columns. Verify a single migration head before rollout.
- Before starting unified runs on a database with old spike checkpoints, archive those checkpoints. The current archive utility can only run on `nexus_test`; other databases need explicit approval and the target-specific process in section 6.
- Existing selective rebuild/decision flows continue independently and publish through Plan Review.

## 10. Implementation sequence

The implementation sequence in the approved plan is complete through rebuild. This Step 8 commit records the final ADR and aligns this document with the implemented routes, schema, checkpoint behavior, rebuild semantics, and tests.
