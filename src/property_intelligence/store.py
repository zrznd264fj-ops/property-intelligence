"""Database operations. Callers own transactions and commit before external I/O."""

from psycopg.types.json import Jsonb


def start_run(db, workflow):
    return db.execute(
        "INSERT INTO intelligence.execution (workflow) VALUES (%s) RETURNING id",
        (workflow,),
    ).fetchone()[0]


def event(db, run_id, kind, job_id=None, attempt=None, detail=None):
    db.execute(
        """INSERT INTO intelligence.execution_event
           (execution_id, kind, job_id, attempt, detail) VALUES (%s,%s,%s,%s,%s)""",
        (run_id, kind, job_id, attempt, detail),
    )


def finish_run(db, run_id, outcome):
    db.execute(
        """UPDATE intelligence.execution SET ended_at=clock_timestamp(), outcome=%s
           WHERE id=%s AND ended_at IS NULL""",
        (outcome, run_id),
    )


def ingest_page(db, source, area, previous, next_checkpoint, records):
    """Atomically persist raw versions, queue new versions and advance the cursor."""
    current = db.execute(
        """SELECT checkpoint FROM intelligence.coverage_scope
           WHERE source_id=%s AND area_code=%s FOR UPDATE""", (source, area),
    ).fetchone()
    if current is None or current[0] != previous:
        raise ValueError("Missing scope or stale checkpoint")
    for external_id, url, body in records:
        record = db.execute(
            """INSERT INTO intelligence.raw_record
               (source_id, area_code, external_id, source_url, body)
               VALUES (%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING RETURNING id""",
            (source, area, external_id, url, body),
        ).fetchone()
        if record:
            raw_id = record[0]
            db.execute(
                """INSERT INTO intelligence.research_job
                   (workflow, source_id, area_code, dedupe_key, payload)
                   SELECT workflow, id, %s, %s, %s FROM intelligence.source WHERE id=%s""",
                (area, f"raw:{raw_id}", Jsonb({"raw_record_id": raw_id}), source),
            )
    db.execute(
        """UPDATE intelligence.coverage_scope SET checkpoint=%s
           WHERE source_id=%s AND area_code=%s""",
        (Jsonb(next_checkpoint), source, area),
    )


def claim(db, run_id, lease_seconds=300):
    if lease_seconds < 1:
        raise ValueError("Lease must be positive")
    run = db.execute(
        """SELECT workflow FROM intelligence.execution
           WHERE id=%s AND ended_at IS NULL FOR SHARE""", (run_id,),
    ).fetchone()
    if run is None:
        raise ValueError("Execution is missing or closed")
    expired = db.execute(
        """SELECT id, execution_id, attempt_count, max_attempts
           FROM intelligence.research_job WHERE workflow=%s AND state='leased'
           AND lease_until <= clock_timestamp()
           ORDER BY lease_until, id LIMIT 100 FOR UPDATE SKIP LOCKED""", run,
    ).fetchall()
    for job_id, owner, attempt, maximum in expired:
        _fail_locked(db, owner, job_id, attempt, maximum, "lease_expired")
    job = db.execute(
        """WITH candidate AS (
             SELECT id FROM intelligence.research_job
             WHERE workflow=%s AND state='queued' AND available_at <= clock_timestamp()
             ORDER BY available_at, id LIMIT 1 FOR UPDATE SKIP LOCKED
           )
           UPDATE intelligence.research_job j
           SET state='leased', execution_id=%s, attempt_count=attempt_count+1,
               lease_until=clock_timestamp() + make_interval(secs => %s)
           FROM candidate WHERE j.id=candidate.id
           RETURNING j.id, j.attempt_count, j.payload""",
        (run[0], run_id, lease_seconds),
    ).fetchone()
    if job:
        event(db, run_id, "claimed", job[0], job[1])
    return job


def _lock_lease(db, run_id, job_id, attempt):
    result = db.execute(
        """SELECT workflow, max_attempts FROM intelligence.research_job
           WHERE id=%s AND execution_id=%s AND attempt_count=%s AND state='leased'
           AND lease_until > clock_timestamp() FOR UPDATE""",
        (job_id, run_id, attempt),
    ).fetchone()
    if result is None:
        raise ValueError("Lease is no longer owned by this attempt")
    return result


def _fail_locked(db, run_id, job_id, attempt, maximum, error_code):
    state = "dead" if attempt >= maximum else "queued"
    db.execute(
        """UPDATE intelligence.research_job
           SET state=%s, execution_id=NULL, lease_until=NULL, last_error=%s,
               available_at=clock_timestamp() + make_interval(secs => %s)
           WHERE id=%s""", (state, error_code, min(3600, 30 * 2 ** (attempt - 1)), job_id),
    )
    event(db, run_id, "dead" if state == "dead" else "retry", job_id, attempt, error_code)


def fail(db, run_id, job_id, attempt, error_code):
    _, maximum = _lock_lease(db, run_id, job_id, attempt)
    _fail_locked(db, run_id, job_id, attempt, maximum, error_code)


def complete(db, run_id, job_id, attempt):
    """Persist any research and call this in the same transaction."""
    _lock_lease(db, run_id, job_id, attempt)
    db.execute(
        """UPDATE intelligence.research_job
           SET state='succeeded', execution_id=NULL, lease_until=NULL, last_error=NULL
           WHERE id=%s""", (job_id,),
    )
    event(db, run_id, "succeeded", job_id, attempt)


def reserve_cost(db, run_id, job_id, attempt, operation_key, pence):
    """True authorizes one dispatch after commit. False includes prior authorization."""
    if pence < 1:
        raise ValueError("Cost must be positive")
    workflow, _ = _lock_lease(db, run_id, job_id, attempt)
    key = (job_id, attempt, operation_key)
    if db.execute(
        """SELECT 1 FROM intelligence.cost_reservation
           WHERE (job_id, attempt, operation_key)=(%s,%s,%s)""", key,
    ).fetchone():
        return False
    day = db.execute("SELECT (clock_timestamp() AT TIME ZONE 'Europe/London')::date").fetchone()[0]
    if not db.execute(
        """UPDATE intelligence.cost_budget SET reserved_pence=reserved_pence+%s
           WHERE workflow=%s AND day=%s AND limit_pence-reserved_pence >= %s
           RETURNING day""", (pence, workflow, day, pence),
    ).fetchone():
        event(db, run_id, "budget_denied", job_id, attempt)
        return False
    db.execute(
        """INSERT INTO intelligence.cost_reservation
           (job_id, attempt, operation_key, workflow, day, pence)
           VALUES (%s,%s,%s,%s,%s,%s)""", (*key, workflow, day, pence),
    )
    event(db, run_id, "cost_reserved", job_id, attempt)
    return True
