"""Bounded, offline acquisition rehearsal. Use only on a disposable database."""

import argparse
import hashlib
import json
import os
from pathlib import Path

import psycopg

from . import store


WORKFLOWS = ("planning", "rmc_rtm", "housing_association")


def load_fixture(db, workflow, path):
    if workflow not in WORKFLOWS:
        raise ValueError("Unknown workflow")
    source = f"fixture:{workflow}"
    with db.transaction():
        run = store.start_run(db, workflow)
        store.event(db, run, "started")
    try:
        with db.transaction():
            with path.open("rb") as handle:
                content = handle.read(65_537)
            if len(content) > 65_536:
                raise ValueError("Fixture exceeds 64 KiB")
            records = json.loads(content)
            if not isinstance(records, list) or len(records) > 100:
                raise ValueError("Expected at most 100 fixture records")
            page = []
            for record in records:
                if not isinstance(record, dict) or any(
                    not isinstance(record.get(key), str) or not record[key]
                    for key in ("external_id", "url", "body")
                ):
                    raise ValueError("Invalid fixture record")
                page.append((record["external_id"], record["url"], record["body"].encode()))
            scope = db.execute(
                """SELECT checkpoint FROM intelligence.coverage_scope
                   WHERE source_id=%s AND area_code='synthetic'""", (source,),
            ).fetchone()
            if scope is None:
                raise ValueError("Fixture scope has not been installed")
            checkpoint = {"sha256": hashlib.sha256(content).hexdigest()}
            if scope[0] != checkpoint:
                store.ingest_page(db, source, "synthetic", scope[0], checkpoint, page)
            store.event(db, run, "fixture_loaded", detail=f"input_records={len(page)}")
            store.finish_run(db, run, "complete")
    except (OSError, ValueError, psycopg.Error) as exc:
        with db.transaction():
            store.event(db, run, "fixture_failed", detail=type(exc).__name__)
            store.finish_run(db, run, "failed")
        raise
    return run


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workflow", choices=WORKFLOWS)
    parser.add_argument("file", type=Path)
    args = parser.parse_args()
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        parser.error("Set TEST_DATABASE_URL to a disposable fixture database")
    try:
        with psycopg.connect(dsn, autocommit=True) as db:
            print(load_fixture(db, args.workflow, args.file))
    except (OSError, ValueError, psycopg.Error) as exc:
        parser.exit(1, f"Fixture run failed ({type(exc).__name__}). Check the run report.\n")


if __name__ == "__main__":
    main()
