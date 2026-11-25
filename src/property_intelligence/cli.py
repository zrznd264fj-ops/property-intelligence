"""Read-only coverage and execution reports for operators."""

import argparse
import json
import os

import psycopg
from psycopg.rows import dict_row


QUERIES = {
    "coverage": "SELECT * FROM intelligence.coverage ORDER BY workflow, source_id, area_code",
    "runs": "SELECT * FROM intelligence.run_report ORDER BY started_at DESC LIMIT 100",
    "failures": "SELECT * FROM intelligence.failure_report ORDER BY id",
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", choices=QUERIES)
    args = parser.parse_args()
    dsn = os.getenv("DATABASE_URL")
    if not dsn:
        parser.error("Set DATABASE_URL")
    try:
        with psycopg.connect(dsn, row_factory=dict_row) as db:
            db.execute("SET TRANSACTION READ ONLY")
            print(json.dumps(db.execute(QUERIES[args.report]).fetchall(), default=str, indent=2))
    except psycopg.Error:
        parser.exit(1, "Database report failed. Check connection settings and database grants.\n")


if __name__ == "__main__":
    main()
