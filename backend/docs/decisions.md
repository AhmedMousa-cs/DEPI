# Architecture Decision Records (ADRs)

## ADR-002: Deferring Full Project Access Control & Audit Triggers to M2
- **Status:** Approved
- **Context:** Core DB models and initial migrations are verified in M1.
- **Decision:** Defer complex RBAC access rules and detailed audit log triggers to Milestone 2 to focus on Project & File Ingestion APIs first.


## ADR-0XX: Langfuse observability — Cloud free-tier keys not provisioned for demo
- **Status:** Accepted (known limitation)
- **Context:** The Langfuse self-host profile exists but is optional (section 9 of the blueprint).
  Cloud free-tier keys were not provisioned for this demo environment.
- **Decision:** Traces/budget middleware still run and degrade gracefully (Tracer._disabled)
  when LANGFUSE_PUBLIC_KEY/LANGFUSE_SECRET_KEY are unset. Documented as a demo-environment
  limitation, not a code defect.
