"""Proposed synchronous Kanban write guard. No background process or I/O outside the board."""
import os
from pathlib import Path
import time
from agent.delegation_context import owned_kanban_task


class Refusal(ValueError):
    """Do not expose environment values or card contents in a refusal."""


def require_run(db, task, run, lock=None):
    """Called after BEGIN IMMEDIATE. PID grace never extends a worker write deadline."""
    if not db.in_transaction or type(run) is not int or not 0 < run < 2**63:
        raise Refusal("RUN_REQUIRED")
    now = int(time.time())
    row = db.execute("""
        SELECT t.claim_lock FROM tasks t JOIN task_runs r
          ON r.id=t.current_run_id AND r.task_id=t.id
        WHERE t.id=? AND r.id=? AND t.status='running' AND r.status='running'
          AND r.ended_at IS NULL AND r.outcome IS NULL
          AND r.claim_lock=t.claim_lock AND length(trim(t.claim_lock))>0
          AND typeof(t.claim_expires)='integer' AND typeof(r.claim_expires)='integer'
          AND t.claim_expires>? AND r.claim_expires>?
        """, (task, run, now, now)).fetchone()
    if row is None or (lock is not None and row[0] != lock):
        raise Refusal("STALE_OR_EXPIRED")
    return now


def worker_lease(db, main_file):
    # Interactive/orchestrator calls have no worker identity. A partial worker
    # identity is not evidence of an operator. Never read identity from tool args.
    fields = ("HERMES_KANBAN_TASK", "HERMES_KANBAN_RUN_ID", "HERMES_KANBAN_CLAIM_LOCK")
    if not any(k in os.environ for k in fields):
        return None
    task = owned_kanban_task()
    lock = os.environ.get(fields[2], "")
    raw = os.environ.get(fields[1], "")
    pinned = os.environ.get("HERMES_KANBAN_DB")
    if (not task or not lock.strip() or not raw.isascii() or not raw.isdecimal()
            or len(raw)>19 or str(int(raw))!=raw):
        raise Refusal("INCOMPLETE_WORKER")
    if (not pinned or not main_file or not Path(pinned).is_absolute()
            or Path(pinned).resolve(strict=True)!=Path(main_file).resolve(strict=True)):
        raise Refusal("BOARD_MISMATCH")
    run = int(raw)
    require_run(db, task, run, lock)
    return task, run, lock


def check_target(db, task, expected_run):
    if owned_kanban_task() and task != owned_kanban_task():
        raise Refusal("TASK_MISMATCH")
    if expected_run is not None:
        require_run(db, task, expected_run)
