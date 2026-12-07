# NEXUS API Documentation (v1.0-mvp)

- **API Base URL:** `http://localhost:8000`
- **Frontend UI URL:** `http://localhost:8080`
- **Interactive Swagger UI:** `http://localhost:8000/docs`
- **OpenAPI Snapshot:** [`docs/openapi-snapshot.json`](./openapi-snapshot.json)

---

## Authentication Flow

NEXUS uses JWT bearer authentication. Obtain an access token via `POST /auth/login` and pass it in the `Authorization: Bearer <token>` header on all protected endpoints.

Demo credentials (created by `python -m app.seed`):
- **PM:** `pm@nexus.test` / `pm12345`
- **Team Leader:** `leader@nexus.test` / `leader12345`

```bash
# 1. Login and capture bearer token
TOKEN=$(curl -s -X POST http://localhost:8000/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email":"pm@nexus.test","password":"pm12345"}' \
  | python -c "import sys,json; print(json.load(sys.stdin)['access_token'])")

# 2. Verify current user
curl -s http://localhost:8000/auth/me \
  -H "Authorization: Bearer $TOKEN"
```

---

## Key Endpoints & Examples

### 1. Projects

```bash
# List projects visible to the signed-in user
curl -s http://localhost:8000/projects \
  -H "Authorization: Bearer $TOKEN"

# Create a new project (PM only)
curl -s -X POST http://localhost:8000/projects \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"name":"Customer Portal MVP","description":"Q1 delivery","target_end_date":"2026-06-30"}'
```

### 2. Sources & Requirements Review

```bash
# Upload a text source (brief, note, or transcript)
curl -s -X POST http://localhost:8000/projects/2/sources \
  -H "Authorization: Bearer $TOKEN" \
  -F "kind=note" \
  -F "title=Sprint Kickoff" \
  -F "content_text=Login must support SSO and rate limiting."

# List extracted requirements
curl -s http://localhost:8000/projects/2/requirements \
  -H "Authorization: Bearer $TOKEN"

# Bulk-decide requirements (approve | reject | modify)
curl -s -X POST http://localhost:8000/projects/2/requirements/decision \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"requirement_ids":[1,2],"decision":"approve"}'
```

### 3. Plan Review & Orchestration

```bash
# Start unified agent orchestration (PM only)
curl -s -X POST http://localhost:8000/projects/2/orchestrator/start \
  -H "Authorization: Bearer $TOKEN"

# Check plan review & health
curl -s http://localhost:8000/projects/2/plan/review \
  -H "Authorization: Bearer $TOKEN"

# Approve a draft plan version (PM only)
curl -s -X POST http://localhost:8000/projects/2/plan/versions/1/approve \
  -H "Authorization: Bearer $TOKEN"
```

### 4. Decision Options & Change Management

```bash
# Compute deterministic decision options for blockers/drift
curl -s http://localhost:8000/projects/2/decisions/options \
  -H "Authorization: Bearer $TOKEN"

# Apply a chosen decision option
curl -s -X POST http://localhost:8000/projects/2/decisions/1/apply \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"option_key":"extend_deadline"}'
```

### 5. Supervisor Recommendations (PM-only)

```bash
# List cross-project deterministic supervisor alerts
curl -s http://localhost:8000/supervisor/recommendations \
  -H "Authorization: Bearer $TOKEN"

# Record PM disposition (approve | reject | modify | request_info | defer)
curl -s -X POST http://localhost:8000/supervisor/projects/2/recommendations/decision \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"rule":"stale_blocker","subject_id":1,"decision":"defer","note":"Waiting on vendor API"}'
```

### 6. Knowledge Graph & GraphRAG

```bash
# Graph overview (counts by node/edge type + last rebuild timestamp)
curl -s http://localhost:8000/projects/2/knowledge-graph/overview \
  -H "Authorization: Bearer $TOKEN"

# Search/list graph nodes (supports q, node_type, limit, offset)
curl -s "http://localhost:8000/projects/2/knowledge-graph/nodes?q=login&limit=20" \
  -H "Authorization: Bearer $TOKEN"

# Node detail with 1-hop incoming/outgoing edges and neighbors
curl -s http://localhost:8000/projects/2/knowledge-graph/nodes/1 \
  -H "Authorization: Bearer $TOKEN"

# Bounded k-hop subgraph (depth clamped to 1..3)
curl -s "http://localhost:8000/projects/2/knowledge-graph/nodes/1/subgraph?depth=2" \
  -H "Authorization: Bearer $TOKEN"

# Deterministic GraphRAG query (returns cited entities, edges, reasoning_path, confidence)
curl -s -X POST http://localhost:8000/projects/2/knowledge-graph/query \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"question":"What risks or blockers affect the login work?"}'

# Trigger async knowledge graph rebuild (PM only, returns 202 Job)
curl -s -X POST http://localhost:8000/projects/2/knowledge-graph/rebuild \
  -H "Authorization: Bearer $TOKEN"

# List candidate LLM-extracted edges awaiting PM review (PM only)
curl -s "http://localhost:8000/projects/2/knowledge-graph/candidates?status=candidate" \
  -H "Authorization: Bearer $TOKEN"

# Verify or reject a candidate edge (PM only, audited)
curl -s -X POST http://localhost:8000/projects/2/knowledge-graph/edges/1/verify \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"decision":"verified"}'
```
