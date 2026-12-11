# NEXUS demo script

**Full flow, M2 → M6-B plus execution updates, selective rebuild and the decision engine, ~18-24 minutes.**
The core pipeline and gate is ~13-18 minutes (Act 5 depends on the scope size; the free tier paces
Agent 2 per minute); Acts 9–11 add ~5 and can be cut short if the panel is tight.
Every label below matches the UI exactly.

---

## Before the audience (10 minutes)

```bash
# 1. Services (db, api, worker, frontend — build once; afterwards `docker compose up -d` is enough)
docker compose up -d --build
docker compose exec api python -m app.seed
```

- [ ] http://localhost:8000/health returns `{"status":"ok"}`
- [ ] `docker compose exec api alembic current` prints one revision marked `(head)`
- [ ] `pwsh scripts/verify-demo.ps1` prints `READY - 23/23 checks passed`
- [ ] http://localhost:8080 loads the login screen (served by the `frontend` container)
- [ ] `pm@nexus.test` / `pm12345` signs in and the **Portfolio** page renders cards
- [ ] `GROQ_API_KEY` is set in `.env` (the LLM acts need it)
- [ ] Browser zoom 100%, light theme, English — switch to Arabic at the end

**Token headroom.** The free Groq tier allows 200k tokens per day and 8k tokens per minute per
request. Measured on a 21-task plan: one Agent 4 review is **~13k tokens in under a minute** (the
evidence is bundled into a single read, and the client waits on `Retry-After` if a burst is
throttled). Agent 2 is now batched (3 requirements per call, then a dependency reconciliation call);
on a 19-requirement scope it took **3-7 minutes and 25-40k tokens** on the free tier, because the 8k
TPM limit paces seven sequential calls. For the live Act 5, either approve fewer requirements in
Act 4, rehearse on 8-10, pre-run Agent 2, or narrate the job while it runs.
Check today's spend before the demo:

```bash
docker compose exec db psql -U nexus -d nexus -c \
  "select coalesce(sum(total_tokens),0) from agent_runs where created_at >= current_date;"
```

**Rate-limit fallback:** if the provider answers 413/429, do not debug on stage. Use
**Automatic checks only** on the Plan review tab — it saves a real review from the same
deterministic checks, instantly and for free. Say it out loud: *"the LLM is optional; the
checks are not."*

**Pre-reviewed plan.** To spend the demo on the decision instead of the pipeline, open a project
whose latest draft already carries an Agent 4 review: Plan review shows **Waiting for your
decision**, **Approve plan** is enabled, and one confirm writes the dates.

**Freshness check:** if the project you demo already has a draft, open **Plan review**.
The pre-flight's `draft dates match project` line compares the latest draft's snapshot with the
live project dates; if it fails, the draft is stale. If approving later says the inputs changed,
re-run Agent 3 (the `⋯ More` menu → *Re-run Agent 3*) then review again. Two minutes, before the
audience.

**Safety net (once, before you rehearse).** Approving a plan is irreversible: it writes the task
dates, closes the gate and archives the draft risks. Take a snapshot first, so a wrong click costs
30 seconds instead of a rebuild:

```powershell
pwsh scripts/backup-demo.ps1        # dumps nexus into backups/ and prints the project state
pwsh scripts/restore-demo.ps1 -Yes  # restores the newest dump, then re-runs the pre-flight
pwsh scripts/verify-demo.ps1        # 22 read-only checks, exits 1 if the demo is not ready
```

`restore-demo.ps1` stops the api and worker, recreates the database, runs `alembic upgrade head`,
starts the services again and then runs the pre-flight. To prove a dump without touching the live
database, restore it into a scratch one: `pwsh scripts/restore-demo.ps1 -TargetDb nexus_restoretest`.
The pre-flight covers health, the single Alembic head, the worker, the PM login, the draft and its
gate state, warnings, risks, task dates, change requests, open jobs, the target end date, that the
draft was built from the current project dates, the milestone and the computed decision options,
the portfolio chips, the PDF and today's token spend — and it never approves, rejects, rebuilds or
writes a decision.

**Session length.** `.env` sets `JWT_EXPIRE_MINUTES=480` for the demo so a long rehearsal never
expires mid-session; the default in `.env.example` stays 60.

---

## Act 0 · Sign in (30 s)

1. Sign in as `pm@nexus.test` / `pm12345`.

> "One login, one workspace. Every decision from here on is attributed and audited."

---

## Act 1 · Portfolio — the PM's morning screen (1 min)

1. **Portfolio** opens first. Point at the four segments: **Projects · Resources · Risks · ✦ Assistant**.
2. **Projects**: health badges, hours-weighted progress, next deadline.
3. **Resources**: utilization bars; a name appearing on two projects is flagged.
4. **Risks**: severity-grouped (schedule, aging drafts, scope gaps, overallocation, conflicts).
5. **✦ Assistant**: ask *"Which risks should I act on first?"*

> "This is computed from the database — no LLM, no guessing. The assistant reads the same snapshot
> and can only suggest projects that exist."

---

## Act 2 · Create the project (1.5 min)

1. **Projects** → **+ New project**.
2. Name: `Clinic Appointment Booking`.
3. **Target end date**: four weeks out — this is the deadline the **Absorb Delay** option measures its
   buffer against, so the decision acts (9–11) need it.
4. Paste the brief from `docs/project-a-brief.md`.
5. Save, then **Sources** tab → upload `demo_data/project-a-transcript.txt`.

> "The brief and the transcript are the only inputs. Uploads are treated as untrusted text —
> an injection guard strips instructions aimed at the model."

---

## Act 3 · Team and capacity (1 min)

1. **Team** tab → **Import CSV** → `demo_data/project-a-team.csv`.
2. Edit one member's **capacity hours per week** to show it persists.
3. Set Team Leader: Omar Hassan → `leader@nexus.test`.

> "Capacity is not decoration: Agent 3 uses it to detect overload, and Agent 4 reports it."

---

## Act 4 · Agent 1 — from documents to requirements (2 min)

1. **Scope review** tab → **Run extraction**.
2. Watch the job line (`agent1.extract`, progress %) — it is a real background job, not a spinner.
3. Requirements appear grouped by module with priorities and open questions.
4. Point at the **coverage gaps** section: what the brief never mentions.
5. Short on time? **Accept all & run agents** chains: approve every draft → approve the scope →
   gap analysis → Agent 2 → Agent 3 (~8 minutes on the free tier, because of Act 5's batching).

> "Nothing here is approved yet. Approving the scope is the first PM gate."

---

## Act 5 · Agent 2 — stories and tasks (2-7 min)

1. **Work plan** tab → **Run Agent 2**.
2. Show stories → tasks, estimates, dependencies and the owner column. Owners start **Unassigned**
   on purpose: Agent 4 caps its confidence and files a risk, and the PM assigns work in the task
   editor. Do not "fix" it before Act 7 — it is part of the review story.
3. Show **coverage**: every approved requirement is traced to a story.
4. **Approve all drafts**, or edit/reject one item to show PM control survives a re-run.

> "The agent proposes; the PM decides every item. Re-running Agent 2 keeps your decisions."

---

## Act 6 · Agent 3 — deterministic scheduling (1.5 min)

1. **Schedule** tab → **Run Agent 3**.
2. Show the **critical path** chain, **conflicts** and **capacity** (overloaded members).
3. Show the **explanation** (LLM prose) next to the numbers (code).
4. The Schedule tab is **preview-only**: there is no approve button. The decision happens in
   Plan review (Act 7), which writes these same dates as one versioned approval.

> "The dates come from CPM in Python. The model only writes the explanation — it cannot move a date."

---

## Act 7 · Agent 4 — plan review and the gate (2.5 min) ⭐

1. **Plan review** tab. Version chips: the draft Agent 3 saved.
2. The header has **one primary action** that follows the flow. If the draft is unreviewed:
   **Review with Agent 4**.
3. While it runs, explain: *"Agent 4 reads a deterministic brief — health, critical path share,
   per-member load — then files risks through validated tools."*
4. When it lands, show:
   - **Plan health** card: delivery signal, days late/early, zero-float tasks, overloaded members,
     attention points, and the **evidence cap** on confidence.
   - Verdict / recommendation / confidence badges and the limitations list.
5. The review opens the gate automatically — the badge reads **Waiting for your decision**.
6. **Approve plan** → acknowledge the current warnings → *"Plan vN approved — N task date(s) written."*
   This is the **only** place dates are written; the legacy Schedule decision returns `410 Gone`.

> "The model cannot approve. Confidence is capped by evidence: no target date or unassigned work
> means it is not allowed to say 'high'. A blocked verdict cannot recommend approval."

Fallback: **Automatic checks only** — same panel, `source=rules`, zero tokens.

---

## Act 8 · Delivery tracking + Gantt (1 min)

1. **Schedule** tab: the gate just wrote the dates, so the Gantt has real bars
   (done = green, critical = orange, overdue = dashed).
2. On a task: **▶ Start** → **%** → **Done**.
3. Chips update (overall %, done/total, in progress, overdue).
4. Go back to **Portfolio**: the project card reflects the new progress immediately.

> "Status and percent are human-recorded; the plan dates stay behind the gate."

---

## Act 9 · Execution updates — the team reports, the PM is notified (1.5 min)

1. **Updates** tab. The form is **Submit Execution Update**; the feed below is
   **Updates & History Feed**.
2. **Linked Task**: pick a task that is still `todo` (not one you started in Act 8).
3. **Update Type**: **Blocker** · **Severity Hint**: **High / Critical**.
4. **Update Text**: `The clinic's third-party API is not responding yet.` → **Submit Update**.
5. The feed shows the post with its type, status and task badge; the linked task turns **blocked**
   for execution tracking. The published plan does not change.
6. Open the bell (**🔔**) in the top bar: **Critical Blocker Reported**, recorded against the
   project. Clicking marks it read and navigates to the linked tab (Decision center for a
   supervisor recommendation, Updates for an execution event).

> "The interpreter classifies the text — LLM first, deterministic fallback — but it can only flag
> execution state and notify the PM. It cannot move a date."

---

## Act 10 · Decision engine — computed options, applied through the gate (2.5 min)

1. **Decisions** tab. The options load automatically from the approved plan — there is no free-text
   box and no model call.
2. Four cards: **Absorb Delay in Buffer**, **Reassign Task Load**,
   **Defer Non-Critical Tasks to Milestone**, **Fast-Track & Parallelize**. Each shows its computed
   impact, the affected task count (`· N task(s)`), its trigger and **Not available** when the
   project data does not support it.
3. Explain the feasibility: Absorb needs slack between the plan's end and the target end date (or
   remaining float), Defer needs an upcoming milestone with a due date, and the other two are
   computed from team load and the critical path. Clicking an unavailable card says
   *"This option does not fit the current plan."*
4. Click a feasible option (usually **Reassign Task Load**) → the form fills the decision title and
   rationale. Edit the rationale if you want.
5. **Record & apply rebuild** → the page confirms *"Decision recorded. Draft vN is waiting in Plan
   review."* with an **Open Plan review** button. Recording alone never moves a date.
6. **Latest rebuild result** shows the run, its trigger, the preserved/regenerated task counts and
   the before → after end date. **Refresh** re-reads it.
7. **Open Plan review** → **Review with Agent 4** (or **Automatic checks only**) → **Approve plan**.
   The dates are published only now.

> "The options are not canned text: feasibility, target member, milestone and affected tasks are
> read from this project's approved plan, team load and milestones. Applying one still ends at the
> same gate, and a second rebuild returns 409 while a draft is waiting."

---

## Act 11 · Decision memory — every choice is auditable (1 min)

1. Still in **Decisions** → **Past decisions** lists every recorded decision, newest first: title,
   status, the chosen option key, the PM's rationale and the date. It is history, not a control.
2. **Recompute options** re-reads the live plan. Reading never writes: the numbers only move when
   the plan, team or milestones change.
3. Recorded decisions survive a reload because they live in PostgreSQL, not in the browser.
4. If a draft is already waiting, **Record & apply rebuild** returns 409
   *"Approve or reject plan vN in Plan review before applying a decision."* Approve or reject that
   draft before applying another.

> "Decision memory is the audit trail: what was decided, why, and which option was chosen. It is
> separate from the Decision center, which ranks cross-project recommendations."

---

## Act 12 · Change management (2 min)

0. If Act 10's draft is still open, approve or reject it in Plan review first — accepting another
   change returns `change_plan_pending` (`409`).
1. **Work plan** tab → **Change…** on an approved task.
2. Change the **end date**; write a reason → **Propose with impact analysis**.
3. **Changes** tab shows the diff, the **deterministic impact** (critical delay, dependent tasks,
   capacity) and severity. Nothing is applied yet.
4. **Accept proposal** → this stages a **draft plan version**. The published plan stays live and the
   card moves to **Awaiting plan approval**.
5. **Review plan** → Plan review opens on that version → **Review with Agent 4** (or
   **Automatic checks only**). Saving the review opens the gate.
6. **Approve plan** → acknowledge the warnings → *"Change published. The task edits and schedule
   are live."*
7. Back to **Changes**: the card is **Published** and links to its version. Work plan and the
   Schedule Gantt show the new end date; the audit log keeps before/after.

> "Accepting the proposal changes nothing yet. The same gate that approves a plan publishes the
> change — one decision, one version."

---

## Act 13 · Knowledge graph and GraphRAG (1.5 min)

1. **Knowledge Graph** tab (PM) → the overview shows node/edge counts and the last rebuild.
2. Click a task node: the detail panel lists its outgoing/incoming edges
   (`CONTAINS_TASK`, `DEPENDS_ON`, `ASSIGNED_TO`, `INDICATES_RISK`) with neighbour labels,
   reason and verification status. Every deterministic edge is **verified**.
3. Ask *"what depends on the login task?"* → the answer lists a reasoning path with an
   `[e<id>]` citation per edge and ends with **High confidence**. Nothing is generated by a model;
   the bundle is read from PostgreSQL.
4. Explain the candidate path: with `GROQ_API_KEY` set, a new note triggers a rebuild whose LLM
   concepts are stored as **candidate** edges. They render dashed; the panel states that one
   candidate lowers confidence to **Medium**. Approve or reject one → the audit row is written and
   only that decision can make it **verified**.
5. **Rebuild graph** queues `knowledge_graph.rebuild` (PM only, one active job per project).

> "The graph is derived from real foreign keys. A model may propose a concept, but it can never
> mark its own edge as verified — and an unverified edge is never presented as a fact."

---

## Act 14 · PDF report (30 s)

1. Project header → **⬇ Export PDF**.
2. Open it: status, health, Gantt, tasks table, risks, governance footer.

> "Same numbers as the screen, generated server-side, Arabic shaping included."

---

## Act 15 · Arabic + dark mode (30 s)

1. Toggle **العربية** → the shell flips to RTL; dates render in the Arabic locale.
2. Toggle dark mode.
3. Reload: both choices persist.

---

## Act 16 · Team leader view (30 s)

1. Sign out → `leader@nexus.test` / `leader12345`.
2. Only the assigned project, read-only: no plan review, no gates, no portfolio.
3. (Optional) `curl` an approval as the TL → `403`.

> "Roles are enforced in the API, not hidden in the UI."

---

## If the panel asks what is next

Be straight about the remaining gaps:

- **No Agent 5 / autonomous portfolio supervisor.** Portfolio supervision is a deterministic rule
  layer: it surfaces evidence and recommended next steps, but every disposition remains a PM decision.
- **No automatic event → rebuild.** A blocker notifies the PM and marks execution state; the PM
  chooses rebuild or a decision. That is deliberate: autonomous agents never move a published plan.
- **Polling, not push.** Updates and notifications refresh by polling (no WebSocket/SSE), and
  notifications are in-app only.
- **Four fixed option types.** No free-form what-if simulator.
- **No undo or reopen.** A published plan is corrected with a new change draft, never rewound.
- **GraphRAG is keyword + traversal, not embeddings.** Entity resolution is exact-key only, so
  paraphrased concepts do not merge in v1; candidate extraction is best-effort per source.
- **No frontend test suite.** CI syntax-checks the frontend and runs the backend suite.

> "The gate is the product: every agent output, rebuild and decision ends as a draft that a human
> approves. What is missing is autonomy above the portfolio, not control inside it."

---

## If something goes wrong

| Symptom | Cause | Fix |
|---|---|---|
| Login says *"Cannot reach the server"* | Docker Desktop stopped | `docker compose up -d db api worker` |
| Job stuck at `queued` | worker not running | `docker compose up -d worker` |
| Job `failed` with 429 | provider rate limit | **Automatic checks only** |
| Job `failed` with 413 *Request too large* | one request is over the provider's per-minute token limit | **Automatic checks only**, or review a smaller plan |
| Job `failed` with `BudgetExceeded` | the job already spent its `LLM_MAX_TOKENS_PER_JOB` | re-run the review; raise the limit only if a real review needs more |
| Approve returns `inputs_changed` | tasks, dates or team changed after the review | normal draft: `⋯ More` → **Re-run Agent 3** → review again; change draft: **Reject plan** → propose the change again |
| Approve returns `warnings_changed` (409) | the warnings were refreshed since you read them | reopen the gate, read the new warnings, acknowledge again |
| **Accept proposal** returns `change_plan_pending` (409) | another change draft is already waiting | open Plan review and approve/reject that draft first |
| **Accept proposal** returns `change_inputs_changed` (409) | the task was edited since you proposed | propose the change again from Work plan |
| **Accept proposal** returns `change_schedule_infeasible` (422) | the requested dates clash with dependencies or the working calendar | move the dates; the proposal stays pending |
| **Record & apply rebuild** returns 409 `Approve or reject plan vN in Plan review before rebuilding.` | a draft is already waiting | open Plan review, approve or reject it, then apply the decision |
| **Record & apply rebuild** returns 409 *already applied* | the same decision was applied twice | refresh **Past decisions**; record a new decision instead |
| A blocker notification never appears | the bell was loaded before the update was submitted | reopen the bell; notifications are polled and in-app only |
| An update shows the wrong category | the free text was ambiguous | set **Update Type** explicitly — the type you pick is what gets stored |
| UI shows old behaviour | cached JS/CSS | reload with `Ctrl+F5` (files are cache-busted by version) |
| Old data in the way | previous demo runs | create a fresh project; or restore the snapshot (below) |

---

## Reset for a clean run

```powershell
pwsh scripts/restore-demo.ps1 -Yes   # newest dump + alembic upgrade head + pre-flight
```

`restore-demo.ps1` stops the api and worker, recreates the database, restores the newest dump,
runs `alembic upgrade head`, starts the services and re-runs `verify-demo.ps1`. To prove a dump
without touching the live database: `pwsh scripts/restore-demo.ps1 -TargetDb nexus_restoretest`.

Do **not** use `docker compose down -v` for a reset: it drops the volume and every published plan,
then you are rebuilding the demo project from scratch on stage.


---

## Verified 3-Project End-to-End Script (v1.0-mvp)

The commands below were executed end-to-end against `http://localhost:8000` using the three golden
projects (`evals/golden/project-{a,b,c}-*`). Every request body uses UTF-8 encoding so Arabic and
Unicode transcripts pass cleanly.

### 1. Authenticate & Create the 3 Projects

```powershell
$API = "http://localhost:8000"
$PM = (Invoke-RestMethod -Method Post "$API/auth/login" -ContentType "application/json" `
  -Body '{"email":"pm@nexus.test","password":"pm12345"}').access_token
$H = @{ Authorization = "Bearer $PM" }

function New-Proj($name, $goal, $briefPath, $txPath, $start, $end) {
  $brief = [System.IO.File]::ReadAllText((Resolve-Path $briefPath))
  $tx = [System.IO.File]::ReadAllText((Resolve-Path $txPath))
  $body = @{ name=$name; goal=$goal; brief=$brief; transcript=$tx; start_date=$start; end_date=$end } | ConvertTo-Json -Depth 5
  Invoke-RestMethod -Method Post "$API/projects" -Headers $H `
    -ContentType "application/json; charset=utf-8" `
    -Body ([System.Text.Encoding]::UTF8.GetBytes($body))
}

$pA = New-Proj "Project A: Clinic Booking" "Online clinic appointment booking" "evals/golden/project-a-brief.md" "evals/golden/project-a-transcript.txt" "2026-12-07" "2027-02-01"
$pB = New-Proj "Project B: GreenCart" "Online grocery delivery" "evals/golden/project-b-brief.md" "evals/golden/project-b-transcript.txt" "2026-12-07" "2027-03-01"
$pC = New-Proj "Project C: FixMate" "Home services marketplace" "evals/golden/project-c-brief.md" "evals/golden/project-c-transcript.txt" "2026-12-07" "2027-01-15"
```

- **Expected:** Three distinct project IDs returned (`A`, `B`, `C`), each in `setup` status with `2` sources (`Project Brief`, `Initial transcript`).

### 2. Project A (Clinic Booking) — Team, Agent 1 Extraction & Scope Approval Gate

```powershell
Invoke-RestMethod -Method Post "$API/projects/$($pA.id)/team" -Headers $H `
  -ContentType "application/json" `
  -Body '{"name":"Dr. Sara","role_title":"Backend Dev","capacity_hours_per_week":40,"skills":["Python","FastAPI"]}'

$orchA = Invoke-RestMethod -Method Post "$API/projects/$($pA.id)/orchestrator/start" -Headers $H
# Poll /jobs/$($orchA.id) until status == "waiting_for_pm" (progress == 100)

$reqsA = Invoke-RestMethod -Uri "$API/projects/$($pA.id)/requirements" -Headers $H
$decBody = @{ ids = @($reqsA | ForEach-Object { $_.id }); decision = "approved" } | ConvertTo-Json
Invoke-RestMethod -Method Post "$API/projects/$($pA.id)/requirements/decision" -Headers $H -ContentType "application/json" -Body $decBody
Invoke-RestMethod -Method Post "$API/projects/$($pA.id)/scope/approve" -Headers $H -ContentType "application/json" -Body '{}'
```

- **Expected:**
  - `GET /projects/{A}/requirements` returns extracted requirements (`18` on golden Project A).
  - `POST /scope/approve` returns `{"project_status":"planning","gate":"completed",...,"counts":{"draft":0,"approved":18,"rejected":0,"unverified_drafts":0}}`.
  - **Capture:** Screenshot of **Scope review** tab and Langfuse trace ID from `agent_runs` (when `LANGFUSE_*` keys are set).

### 3. Project B (GreenCart) — Multi-Project Isolation & Knowledge Graph Rebuild

```powershell
Invoke-RestMethod -Method Post "$API/projects/$($pB.id)/knowledge-graph/rebuild" -Headers $H
Invoke-RestMethod -Uri "$API/projects/$($pB.id)/knowledge-graph/overview" -Headers $H
```

- **Expected:** `total_nodes: 12`, `total_edges: 10` (`2` `source` nodes, `10` `concept` nodes linked to their source via `candidate` `RELATED_TO` edges), completely isolated from Project A and Project C.

### 4. Project C (FixMate) — Portfolio, Supervisor & GraphRAG Grounding

```powershell
Invoke-RestMethod -Method Post "$API/projects/$($pC.id)/knowledge-graph/rebuild" -Headers $H
Invoke-RestMethod -Uri "$API/projects/$($pC.id)/knowledge-graph/overview" -Headers $H
Invoke-RestMethod -Method Post "$API/projects/$($pC.id)/knowledge-graph/query" -Headers $H `
  -ContentType "application/json" -Body '{"question":"What services does FixMate support?"}'

$cands = Invoke-RestMethod -Uri "$API/projects/$($pC.id)/knowledge-graph/candidates" -Headers $H
Invoke-RestMethod -Method Post "$API/projects/$($pC.id)/knowledge-graph/edges/$($cands[0].id)/verify" -Headers $H `
  -ContentType "application/json" -Body '{"decision":"verified"}'

Invoke-RestMethod -Uri "$API/portfolio/overview" -Headers $H
Invoke-RestMethod -Uri "$API/supervisor/recommendations" -Headers $H
```

- **Expected:**
  - `overview`: `total_nodes: 20`, `total_edges: 18`.
  - `query`: `entities: 20`, `relationships: 18`, `confidence: "medium"` (until all returned edges are verified).
  - `verify`: promotes the selected edge to `verification_status: "verified"` and writes an audit row.
  - `portfolio/overview`: lists all projects (`summary.total >= 3`).
  - `supervisor/recommendations`: returns deterministic portfolio alerts once projects have approved tasks/milestones/blockers.
  - **Capture:** Screenshot of **Knowledge Graph** tab (`http://localhost:8080`) showing connected subgraph, **Selected entity**, and **Candidate edges**, plus **Decision center** recommendations.
