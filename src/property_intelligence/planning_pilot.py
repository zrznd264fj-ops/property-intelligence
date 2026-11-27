"""Read-only scorecard for the frozen planning pilot."""
import argparse
import json
import os

import psycopg
from psycopg.rows import dict_row

SCORECARD = """WITH cohort AS (
  SELECT j->'cohort' AS members
  FROM intelligence.raw_record AS r
  CROSS JOIN LATERAL (SELECT convert_from(r.body,'UTF8')::jsonb AS j) AS payload
  WHERE r.source_id = 'planning:authority-inventory'
    AND r.external_id = 'pilot8:planning:2026-11-25'
  ORDER BY r.id LIMIT 1
), checks AS (
  SELECT lower(e->>'authority') AS authority, upper(e->>'reference') AS reference,
         r.id AS matched_id, r.source_url, convert_from(r.body,'UTF8')::jsonb AS body
  FROM cohort
  CROSS JOIN LATERAL jsonb_array_elements(members) AS e
  LEFT JOIN intelligence.raw_record AS r
    ON r.id = (e->>'raw_id')::bigint AND r.source_id = e->>'source'
    AND r.area_code = e->>'authority' AND r.external_id = e->>'reference'
)
SELECT count(*) AS sample_size,
       count(*) - count(DISTINCT (authority, reference)) AS duplicate_references,
       count(*) FILTER (WHERE matched_id IS NULL) AS missing_records,
       count(*) FILTER (WHERE nullif(body->>'stage','') IS NOT NULL) AS stage_recorded,
       count(*) FILTER (WHERE body->>'units' ~ '^[1-9][0-9]*$') AS positive_unit_counts,
       count(*) FILTER (WHERE source_url ~ '^https?://') AS source_links,
       count(*) FILTER (WHERE nullif(body->>'developer','') IS NOT NULL) AS developer_field_populated
FROM checks"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--failure-drill", action="store_true")
    args = parser.parse_args()
    if args.failure_drill:
        dsn = "postgresql://127.0.0.1:1/postgres?connect_timeout=3"
    else:
        dsn = os.getenv("PILOT_DATABASE_URL")
        if not dsn:
            parser.exit(1, "Set PILOT_DATABASE_URL for the planning pilot.\n")
    try:
        with psycopg.connect(dsn, row_factory=dict_row, connect_timeout=5) as conn:
            conn.execute("SET TRANSACTION READ ONLY")
            result = conn.execute(SCORECARD).fetchone()
    except psycopg.OperationalError:
        parser.exit(2, "Planning pilot database connection failed.\n")
    except psycopg.Error:
        parser.exit(3, "Planning pilot scorecard query failed. Check database permissions.\n")
    if result["sample_size"] != 100 or result["missing_records"] or result["duplicate_references"]:
        parser.exit(4, "The frozen planning sample failed integrity checks.\n")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
