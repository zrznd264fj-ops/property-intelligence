"""Fetch a London validation-date window and emit replayable PostgreSQL SQL."""
import argparse
from datetime import date
import json
from pathlib import Path
from urllib.parse import quote
from urllib.request import Request, urlopen

BASE = "https://planningdata.london.gov.uk/api-guest/applications"
SOURCE = "gla-planning-london-datahub"
FIELDS = [
    "id", "lpa_name", "lpa_app_no", "valid_date", "last_updated", "status",
    "decision", "application_type", "application_type_full", "description",
    "url_planning_app", "postcode", "site_name", "site_number", "street_name",
    "centroid", "application_details.lead_developer_company_name",
]


def fetch(start, end):
    query = {
        "size": 10000,
        "track_total_hits": True,
        "_source": FIELDS,
        "query": {"range": {"valid_date": {
            "gte": start.strftime("%d/%m/%Y"), "lte": end.strftime("%d/%m/%Y"),
        }}},
    }
    request = Request(BASE + "/_search", json.dumps(query).encode(), {
        "Content-Type": "application/json",
        "X-API-AllowRequest": "be2rmRnt&",
    })
    with urlopen(request, timeout=90) as response:
        return json.load(response)


def literal(value):
    return "'" + str(value).replace("'", "''") + "'"


def applications(response):
    result = response["hits"]
    hits = result["hits"]
    if result["total"] != {"value": len(hits), "relation": "eq"} or response.get("timed_out") or response.get("_shards", {}).get("failed"):
        raise ValueError("Incomplete response. Retry or split the date range.")
    records = {}
    for hit in hits:
        item = hit["_source"]
        area, reference = item["lpa_name"].strip(), item["lpa_app_no"].strip()
        if not area or not reference:
            raise ValueError("Application is missing its authority or reference.")
        record = {field: item[field] for field in FIELDS if field in item}
        developer = (item.get("application_details") or {}).get("lead_developer_company_name")
        if developer:
            record["application_details"] = {"lead_developer_company_name": developer}
        key = (area, reference)
        if key in records and records[key] != record:
            raise ValueError(f"Conflicting source records for {key}")
        records[key] = record
    return records


def statements(response):
    records = applications(response)
    yield (
        "insert into intelligence.source (id, workflow, name) values "
        f"('{SOURCE}', 'planning', 'Planning London Datahub') on conflict do nothing;\n"
        "insert into intelligence.coverage_scope (source_id, area_code, country) values\n"
        + ",\n".join(f"('{SOURCE}', {literal(area)}, 'England')" for area in sorted({k[0] for k in records}))
        + "\non conflict do nothing;"
        if records else "select 0;"
    )
    rows = []
    for (area, reference), record in sorted(records.items()):
        source_url = BASE + "/_source/" + quote(record["id"], safe="")
        payload = json.dumps(record, sort_keys=True, ensure_ascii=True).encode().hex()
        rows.append(f"('{SOURCE}', {literal(area)}, {literal(reference)}, {literal(source_url)}, decode('{payload}', 'hex'))")
    for offset in range(0, len(rows), 300):
        yield (
            "with imported as (insert into intelligence.raw_record "
            "(source_id, area_code, external_id, source_url, body) values\n"
            + ",\n".join(rows[offset:offset + 300])
            + "\non conflict (source_id, area_code, external_id, body_sha256) do nothing returning 1) "
            "select count(*) as inserted from imported;"
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("start", type=date.fromisoformat)
    parser.add_argument("end", type=date.fromisoformat)
    parser.add_argument("--snapshot", type=Path, help="Replay a saved API response.")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.start > args.end:
        parser.error("Start must be on or before end.")
    response = json.loads(args.snapshot.read_text()) if args.snapshot else fetch(args.start, args.end)
    queries = list(statements(response))
    args.output.mkdir(parents=True, exist_ok=True)
    for index, query in enumerate(queries):
        (args.output / f"{index:03}.sql").write_text(query + "\n")


if __name__ == "__main__":
    main()
