"""Non-destructively archive checkpoints from the retired spike graph."""
from __future__ import annotations

import re

from sqlalchemy.engine import make_url

from app.config import settings
from app.orchestrator.checkpoints import postgres_checkpointer
from app.orchestrator.state import GRAPH_VERSION as SPIKE_GRAPH_VERSION

ARCHIVE_SUFFIX = ":legacy-spike"
CHECKPOINT_TABLES = ("checkpoint_writes", "checkpoint_blobs", "checkpoints")
ACTIVE_JOB_STATUSES = ("queued", "running", "waiting_for_pm")
_THREAD_RE = re.compile(r"^project:([1-9][0-9]*)$")


def archive_spike_checkpoints(
    database_url: str | None = None, *, project_ids: set[int] | None = None,
) -> list[dict]:
    """Move every checkpoint row for each spike thread to a legacy thread id.

    The utility is intentionally restricted to ``nexus_test``. It updates only the thread key;
    checkpoint payloads, metadata, ids and writes are preserved. A pre-existing destination or
    mixed graph versions fails closed rather than merging checkpoint histories.
    """
    url = database_url or settings.database_url
    if make_url(url).database != "nexus_test":
        raise RuntimeError("Checkpoint archiving is restricted to the nexus_test database.")

    archived: list[dict] = []
    with postgres_checkpointer(url) as saver:
        conn = saver.conn
        with conn.transaction():
            conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                         ("nexus.spike_checkpoint_archive",))
            candidates = conn.execute(
                "SELECT DISTINCT thread_id FROM checkpoints "
                "WHERE metadata ->> 'graph_version' = %s ORDER BY thread_id",
                (SPIKE_GRAPH_VERSION,),
            ).fetchall()
            for row in candidates:
                source = row["thread_id"]
                match = _THREAD_RE.fullmatch(source)
                if match is None:
                    continue
                project_id = int(match.group(1))
                if project_ids is not None and project_id not in project_ids:
                    continue
                target = f"{source}{ARCHIVE_SUFFIX}"

                # Start/retry paths serialize on the project/job rows. Holding both prevents a
                # worker from claiming an orchestration job while its checkpoint key is moving.
                conn.execute("SELECT id FROM projects WHERE id = %s FOR UPDATE", (project_id,))
                jobs = conn.execute(
                    "SELECT id, status FROM jobs WHERE project_id = %s AND type = 'orchestrator.run' "
                    "FOR UPDATE",
                    (project_id,),
                ).fetchall()
                if any(job["status"] in ACTIVE_JOB_STATUSES for job in jobs):
                    raise RuntimeError(f"Project {project_id} has an active orchestrator job; archive it while idle.")

                versions = {
                    item["graph_version"]
                    for item in conn.execute(
                        "SELECT DISTINCT metadata ->> 'graph_version' AS graph_version "
                        "FROM checkpoints WHERE thread_id = %s",
                        (source,),
                    ).fetchall()
                }
                if versions != {SPIKE_GRAPH_VERSION}:
                    raise RuntimeError(f"Checkpoint thread {source} contains mixed graph versions.")

                counts: dict[str, int] = {}
                destination_counts: dict[str, int] = {}
                for table in CHECKPOINT_TABLES:
                    counts[table] = conn.execute(
                        f"SELECT count(*) AS n FROM {table} WHERE thread_id = %s", (source,)
                    ).fetchone()["n"]
                    destination_counts[table] = conn.execute(
                        f"SELECT count(*) AS n FROM {table} WHERE thread_id = %s", (target,)
                    ).fetchone()["n"]
                if any(destination_counts.values()):
                    raise RuntimeError(f"Checkpoint archive destination already exists: {target}")
                if counts["checkpoints"] == 0:
                    continue

                for table in CHECKPOINT_TABLES:
                    conn.execute(f"UPDATE {table} SET thread_id = %s WHERE thread_id = %s", (target, source))
                archived.append({"project_id": project_id, "source": source, "archive": target,
                                 "rows": counts})
    return archived


def main() -> None:
    rows = archive_spike_checkpoints()
    if not rows:
        print("No spike checkpoint threads found in nexus_test.")
        return
    for row in rows:
        print(f"Archived {row['source']} -> {row['archive']} ({row['rows']})")


if __name__ == "__main__":
    main()
