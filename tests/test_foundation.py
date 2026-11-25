import os
from pathlib import Path

import psycopg
import pytest

from property_intelligence import store


ROOT = Path(__file__).resolve().parents[1]
RECORD = ("record-1", "https://example.invalid/record-1", b"original source bytes")


@pytest.fixture(scope="session")
def dsn():
    base = os.environ.get("TEST_DATABASE_URL")
    if not base:
        pytest.fail("Set TEST_DATABASE_URL to a disposable PostgreSQL cluster")
    from uuid import uuid4
    from psycopg import sql

    database = "property_test_" + uuid4().hex
    with psycopg.connect(base, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(database)))
        target = psycopg.conninfo.make_conninfo(base, dbname=database)
        try:
            with psycopg.connect(target, autocommit=True) as setup:
                for migration in sorted((ROOT / "supabase/migrations").glob("*.sql")):
                    setup.execute(migration.read_text())
            yield target
        finally:
            admin.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(database)))
            admin.execute("DROP ROLE IF EXISTS property_worker, property_reporter")


@pytest.fixture
def db(dsn):
    with psycopg.connect(dsn) as conn:
        conn.execute("TRUNCATE intelligence.source, intelligence.execution, intelligence.property, "
                     "intelligence.organisation, intelligence.cost_budget CASCADE")
        conn.execute("INSERT INTO intelligence.source VALUES ('fixture', 'planning', 'Synthetic')")
        conn.execute("INSERT INTO intelligence.coverage_scope (source_id, area_code, country) "
                     "VALUES ('fixture', 'test', 'Wales')")
        conn.commit()
        yield conn


def ingest(db, records=(RECORD,)):
    store.ingest_page(db, "fixture", "test", {}, {"page": 1}, records)


def test_ingest_versions_coverage_and_atomicity(db):
    with pytest.raises(psycopg.IntegrityError), db.transaction():
        ingest(db, (RECORD, ("bad", None, b"invalid")))
    assert db.execute("SELECT count(*) FROM intelligence.raw_record").fetchone() == (0,)
    ingest(db)
    store.ingest_page(db, "fixture", "test", {"page": 1}, {"page": 2},
                      (RECORD, (*RECORD[:2], b"updated")))
    with pytest.raises(ValueError, match="stale checkpoint"):
        ingest(db)
    assert db.execute("SELECT observed, queued, expected_count FROM intelligence.coverage").fetchone() == (1, 2, None)
    assert db.execute("SELECT body FROM intelligence.raw_record ORDER BY id").fetchall() == [(RECORD[2],), (b"updated",)]


def test_concurrent_claim_and_expired_attempt(db, dsn):
    ingest(db)
    run = store.start_run(db, "planning")
    other = store.start_run(db, "planning")
    db.commit()
    job_id, attempt, _ = store.claim(db, run)
    with psycopg.connect(dsn) as concurrent:
        assert store.claim(concurrent, other) is None
    db.commit()
    db.execute("UPDATE intelligence.research_job SET lease_until=now()-interval '1 minute'")
    assert store.claim(db, other) is None
    db.execute("UPDATE intelligence.research_job SET available_at=now(), max_attempts=2")
    assert store.claim(db, other)[:2] == (job_id, attempt + 1)
    with pytest.raises(ValueError, match="no longer owned"):
        store.complete(db, run, job_id, attempt)
    store.fail(db, other, job_id, attempt + 1, "fixture_parse_error")
    store.finish_run(db, other, "failed")
    assert db.execute("SELECT state, last_error FROM intelligence.failure_report").fetchone() == (
        "dead", "fixture_parse_error")
    assert db.execute("SELECT kind FROM intelligence.execution_event ORDER BY id").fetchall() == [
        ("claimed",), ("retry",), ("claimed",), ("dead",)]


def test_worker_and_reporter_roles_with_budget(db):
    db.execute("INSERT INTO intelligence.cost_budget (workflow, day, limit_pence) "
               "VALUES ('planning', (clock_timestamp() AT TIME ZONE 'Europe/London')::date, 5)")
    db.execute("SET LOCAL ROLE property_worker")
    ingest(db)
    run = store.start_run(db, "planning")
    job, attempt, _ = store.claim(db, run)
    assert store.reserve_cost(db, run, job, attempt, "over-limit", 6) is False
    assert store.reserve_cost(db, run, job, attempt, "first", 4) is True
    assert store.reserve_cost(db, run, job, attempt, "first", 4) is False
    assert store.reserve_cost(db, run, job, attempt, "second", 2) is False
    with pytest.raises(psycopg.errors.InsufficientPrivilege), db.transaction():
        db.execute("DELETE FROM intelligence.raw_record")
    store.complete(db, run, job, attempt)
    store.finish_run(db, run, "complete")
    db.execute("SET LOCAL ROLE property_reporter")
    assert db.execute("SELECT succeeded FROM intelligence.coverage").fetchone() == (1,)
    assert db.execute("SELECT outcome FROM intelligence.run_report").fetchone() == ("complete",)
    with pytest.raises(psycopg.errors.InsufficientPrivilege), db.transaction():
        db.execute("SELECT * FROM intelligence.raw_record")


def test_multiple_associations_and_review_history(db):
    ingest(db)
    property_id = db.execute("INSERT INTO intelligence.property (uprn, address, country) "
                             "VALUES ('123', 'Synthetic address', 'Wales') RETURNING id").fetchone()[0]
    for name, role in [("Synthetic Developer", "developer"), ("Synthetic Management", "rmc")]:
        organisation_id = db.execute("INSERT INTO intelligence.organisation (name) VALUES (%s) "
                                     "RETURNING id", (name,)).fetchone()[0]
        association = db.execute("INSERT INTO intelligence.property_organisation "
                                 "(property_id, organisation_id, role) VALUES (%s,%s,%s) RETURNING id",
                                 (property_id, organisation_id, role)).fetchone()[0]
        raw_id = db.execute("SELECT id FROM intelligence.raw_record").fetchone()[0]
        for decision in ("inconclusive", "verified"):
            db.execute("INSERT INTO intelligence.evidence "
                       "(association_id, raw_record_id, decision, reviewer, rationale, locator) "
                       "VALUES (%s,%s,%s,'fixture','synthetic decision','fixture field')",
                       (association, raw_id, decision))
    assert db.execute("SELECT count(*) FROM intelligence.evidence").fetchone() == (4,)
    assert db.execute("SELECT decision FROM intelligence.current_evidence").fetchall() == [
        ("verified",), ("verified",)]


def test_offline_workflow_rehearsal(db, dsn, tmp_path):
    from property_intelligence.fixtures import WORKFLOWS, load_fixture

    db.execute((ROOT / "fixtures/setup.sql").read_text())
    db.commit()
    with psycopg.connect(dsn, autocommit=True) as runner:
        for workflow in WORKFLOWS:
            path = ROOT / "fixtures" / f"{workflow}.json"
            load_fixture(runner, workflow, path)
            load_fixture(runner, workflow, path)
        bad = tmp_path / "bad.json"
        bad.write_text('[{"external_id":"missing-fields"}]')
        with pytest.raises(ValueError, match="Invalid fixture record"):
            load_fixture(runner, "planning", bad)
        assert runner.execute(
            "SELECT count(*) FROM intelligence.execution WHERE outcome='failed'"
        ).fetchone() == (1,)
        assert runner.execute("SELECT count(*) FROM intelligence.raw_record").fetchone() == (3,)
        run = store.start_run(runner, "housing_association")
        with runner.transaction():
            assert store.claim(runner, run) is not None
            assert store.claim(runner, run) is None
        assert runner.execute(
            "SELECT count(*) FROM intelligence.research_job WHERE state='queued'"
        ).fetchone() == (2,)
