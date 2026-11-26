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
        roles = ("anon", "authenticated", "service_role", "property_worker", "property_reporter")
        preexisting = {name for (name,) in admin.execute(
            "SELECT rolname FROM pg_roles WHERE rolname = ANY(%s)", (list(roles),)
        )}
        if preexisting.intersection(("property_worker", "property_reporter")):
            admin.execute(sql.SQL("DROP DATABASE {}").format(sql.Identifier(database)))
            pytest.fail("Use a disposable cluster without the platform's worker and reporter roles")
        try:
            for name in roles[:3]:
                if name not in preexisting:
                    privilege = sql.SQL(" BYPASSRLS" if name == "service_role" else "")
                    admin.execute(sql.SQL("CREATE ROLE {} NOLOGIN").format(sql.Identifier(name)) + privilege)
            with psycopg.connect(target, autocommit=True) as setup:
                for migration in sorted((ROOT / "supabase/migrations").glob("*.sql")):
                    setup.execute(migration.read_text())
            yield target
        finally:
            admin.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(database)))
            for name in roles:
                if name not in preexisting:
                    admin.execute(sql.SQL("DROP ROLE IF EXISTS {}").format(sql.Identifier(name)))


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


def test_live_dashboard_and_pipeline_isolation(db):
    from psycopg.types.json import Jsonb

    token = "f" * 64
    db.execute("INSERT INTO intelligence.dashboard_gateway VALUES (true, sha256(convert_to(%s,'UTF8'))) ON CONFLICT (singleton) DO UPDATE SET token_hash=excluded.token_hash", (token,))
    db.execute("""INSERT INTO intelligence.planning_scheme
                  (slug,name,source_id,primary_authority,primary_reference,next_action)
                  VALUES ('fixture-scheme','Fixture scheme','fixture','test','fixture-ref','Check')""")
    ingest(db)
    query = "SELECT public.charm_dashboard(%s,%s,%s,%s)"
    with pytest.raises(psycopg.errors.InsufficientPrivilege), db.transaction():
        db.execute("SET LOCAL ROLE anon")
        db.execute(query, (token, "actor-a", "read", None))
    db.execute("SET LOCAL ROLE service_role")
    with pytest.raises(psycopg.errors.InsufficientPrivilege), db.transaction():
        db.execute(query, ("0" * 64, "actor-a", "read", None))
    entry = Jsonb({
        "requestId": "a8c8ae90-8cea-4dd6-bf38-1bbd3cf53b51",
        "slug": "fixture-scheme", "stage": "Contacted", "fee": "120",
        "note": "Synthetic follow-up",
    })
    for _ in range(2):
        assert db.execute(query, (token, "actor-a", "save", entry)).fetchone()[0] == {"saved": True}
    data = db.execute(query, (token, "actor-a", "read", None)).fetchone()[0]
    assert len(data["pipeline"]) == 1
    assert data["recent"][0]["external_id"] == RECORD[0]
    assert data["planning"][0]["slug"] == "fixture-scheme"
    assert db.execute(query, (token, "actor-b", "read", None)).fetchone()[0]["pipeline"] == []


def test_acquisition_gateways_replay_and_checkpoint(db):
    import base64

    from psycopg.types.json import Jsonb

    db.execute("""INSERT INTO intelligence.source (id,workflow,name) VALUES
                ('companies-house:rmc-rtm:profiles','rmc_rtm','Synthetic CH'),
                ('gla-planning-london-datahub','planning','Synthetic GLA'),
                ('recovery:rmc:acquisition-v8','rmc_rtm','Synthetic archive')""")
    db.execute("""INSERT INTO intelligence.coverage_scope(source_id,area_code,country) VALUES
                ('companies-house:rmc-rtm:profiles','england','England'),
                ('companies-house:rmc-rtm:profiles','wales','Wales'),
                ('gla-planning-london-datahub','Test London','England'),
                ('recovery:rmc:acquisition-v8','england','England')""")
    db.execute("""INSERT INTO intelligence.raw_record(source_id,area_code,external_id,source_url,body)
                VALUES ('recovery:rmc:acquisition-v8','england','companies:12345678',
                    'https://example.invalid/archive',
                    convert_to('{"payload":{"registered_office_postcode":"CF10 1AA"}}','UTF8'))""")

    def encode(payload):
        return base64.b64encode(payload).decode()

    def call(function, step, data):
        from psycopg import sql
        return db.execute(
            sql.SQL("SELECT public.{}(%s,%s)").format(sql.Identifier(function)),
            (step, Jsonb(data)),
        ).fetchone()[0]

    with pytest.raises(psycopg.errors.InsufficientPrivilege), db.transaction():
        db.execute("SET LOCAL ROLE anon")
        call("charm_acquire", "start", {"pilot": True, "area": "wales"})
    db.execute("SET LOCAL ROLE service_role")
    for expected in (1, 0):
        start = call("charm_acquire", "start", {"pilot": True, "area": "wales"})
        assert start["companies"] == ["12606798"]
        saved = call("charm_acquire", "finish", {
            "run": start["run"], "area": "wales",
            "records": [{"company": "12606798", "status": 200,
                         "body": encode(b'{"company_number":"12606798"}')}],
        })
        assert saved["added"] == expected
    scheduled = call("charm_acquire", "start", {"pilot": False, "area": "wales"})
    assert scheduled["companies"] == ["12345678"]
    assert call("charm_acquire", "finish", {
        "run": scheduled["run"], "area": "wales",
        "records": [{"company": "12345678", "status": 404}],
    })["unavailable"] == 1
    assert db.execute("""SELECT checkpoint->>'after' FROM intelligence.coverage_scope
                         WHERE source_id='companies-house:rmc-rtm:profiles' AND area_code='wales'""").fetchone() == ("12345678",)
    for expected in (1, 0):
        start = call("charm_london_acquire", "start", {})
        saved = call("charm_london_acquire", "finish", {
            "run": start["run"],
            "records": [["Test London", "ref-1",
                         "https://planningdata.london.gov.uk/api-guest/applications/_source/abc",
                         encode(b'{"lpa_app_no":"ref-1"}')]],
        })
        assert saved["added"] == expected
        assert saved["received"] == 1
        assert db.execute("""SELECT checkpoint->>'daily_london_validated_through'
                             FROM intelligence.coverage_scope WHERE source_id='gla-planning-london-datahub'""").fetchone() == (saved["end"],)


def test_rmc_review_and_failure_resume(db):
    from psycopg.types.json import Jsonb

    token = "f" * 64
    db.execute("INSERT INTO intelligence.dashboard_gateway VALUES (true, sha256(convert_to(%s,'UTF8'))) ON CONFLICT (singleton) DO UPDATE SET token_hash=excluded.token_hash", (token,))
    db.execute("""INSERT INTO intelligence.commercial_lead
        (lead_key,workflow,status,organisation,scope,scale,evidence_url,reason,next_action,last_checked,
         evidence_score,fit_score,scale_score,timing_score)
        VALUES ('rmc:12345678','rmc_rtm','researched prospect','Fixture','Fixture','Unknown',
         'https://example.invalid/','Needs a check','Check',current_date,1,1,0,0)""")
    db.execute("""INSERT INTO intelligence.source VALUES
        ('companies-house:rmc-rtm:profiles','rmc_rtm','Fixture profiles')""")
    db.execute("""INSERT INTO intelligence.coverage_scope
        (source_id,area_code,country,checkpoint) VALUES
        ('companies-house:rmc-rtm:profiles','wales','Wales','{"after":"12345678"}')""")
    db.execute("SET LOCAL ROLE service_role")
    run = db.execute("SELECT public.charm_acquire('start',%s)",
                     (Jsonb({"area":"wales","pilot":True}),)).fetchone()[0]
    db.execute("SELECT public.charm_acquire('fail',%s)",
               (Jsonb({"run":run["run"],"area":"wales","reason":"Fixture upstream failure"}),))
    query = "SELECT public.charm_rmc_milestone(%s,%s,%s,%s)"
    detail = db.execute(query, (token,"actor-a","read",None)).fetchone()[0]
    assert detail["acquisition_failures"][0]["id"] == run["run"]
    assert detail["acquisition_failures"][0]["batch"]["checkpoint"] == {"after":"12345678"}
    entry = {"lead_key":"rmc:12345678","request_id":"a8c8ae90-8cea-4dd6-bf38-1bbd3cf53b51",
             "outcome":"rejected","rejection_reason":"No independent property evidence"}
    for _ in range(2):
        assert db.execute(query,(token,"actor-a","review",Jsonb(entry))).fetchone()[0] == {"saved": True}
    assert db.execute(query,(token,"actor-a","read",None)).fetchone()[0]["reviews"]["rmc:12345678"]["outcome"] == "rejected"
    assert db.execute(query,(token,"actor-b","read",None)).fetchone()[0]["reviews"] == {}


def test_app_crm_persistence_isolation_and_idempotence(db):
    from psycopg.types.json import Jsonb

    token = "f" * 64
    db.execute("""INSERT INTO intelligence.dashboard_gateway VALUES (true,sha256(convert_to(%s,'UTF8')))
               ON CONFLICT (singleton) DO UPDATE SET token_hash=excluded.token_hash""",(token,))
    db.execute("SET LOCAL ROLE service_role")
    query = "SELECT public.charm_app_data(%s,%s,%s,%s)"

    def call(actor, action, value=None):
        return db.execute(query, (token,actor,action,Jsonb(value))).fetchone()[0]

    entry = {
        "id":"2604f3fd-7bba-482a-9df9-b6a9df51069e",
        "request_id":"7c21d008-9bd1-4a15-856a-93826b2665f9",
        "source_key":"fixture:source","revision":0,"organisation":"Fixture company",
        "site":"Fixture building","stage":"To qualify","contact":"Office",
        "follow_up":"2026-12-03","note":"Check the source",
    }
    assert call("actor-a","crm_save",entry) == {"saved":True}
    assert call("actor-a","crm_save",entry) == {"saved":True}
    current = call("actor-a","crm")[0]
    assert current["follow_up"] == "2026-12-03"
    assert len(current["activity"]) == 1
    assert call("actor-b","crm") == []
    with pytest.raises(psycopg.errors.SerializationFailure), db.transaction():
        call("actor-b","crm_save",{**entry,"revision":1})
    update = {**entry,"revision":1,"stage":"Contacted","note":"Logged call",
              "request_id":"7c21d008-9bd1-4a15-856a-93826b2665f0"}
    assert call("actor-a","crm_save",update) == {"saved":True}
    assert call("actor-a","crm")[0]["revision"] == 2
    assert len(call("actor-a","crm")[0]["activity"]) == 2
    assert isinstance(call("actor-a","map"),list)
    assert isinstance(call("actor-a","companies",{"query":"fixture","offset":0}),list)
