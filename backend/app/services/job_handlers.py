"""Job handlers. Importing this module registers them. Real agent jobs arrive in M4+."""
import time

from app.services.jobs import JobContext, register


@register("demo.echo")
def demo_echo(ctx: JobContext, params: dict) -> str:
    """Smoke-test handler (kept for M3 tests; remove or disable in M9)."""
    steps = max(1, min(int(params.get("steps", 3)), 20))
    delay = max(0.0, min(float(params.get("delay", 0)), 5.0))
    if params.get("fail"):
        raise RuntimeError("demo failure requested")
    for i in range(steps):
        ctx.check_deadline()
        time.sleep(delay)
        ctx.heartbeat(progress=(i + 1) * 100 / steps)
    return f"echo:{params.get('message', '')}"[:255]

import app.services.agent1_job  # noqa: E402,F401  (registers agent1.extract)
import app.services.agent2_job  # noqa: E402,F401  (registers agent2.plan)
import app.services.agent3_job  # noqa: E402,F401  (registers agent3.schedule)
import app.services.agent4_job  # noqa: E402,F401  (registers agent4.review)
import app.services.knowledge_graph_job  # noqa: E402,F401  (registers knowledge_graph.rebuild)
import app.services.orchestrator  # noqa: E402,F401  (registers orchestrator.run)
