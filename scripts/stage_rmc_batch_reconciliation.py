"""Audit numbered report availability and stage the first 2,100 acquisition slots."""
import argparse
import hashlib
import io
import json
import re
from pathlib import Path
from zipfile import ZipFile

CHECKPOINT = "recovery-current/RMC_Coverage_Checkpoint.zip"
REGISTER = "recovery-current/Charm_Living_Full_Lead_Register.zip"


def verified(outer, record, path):
    body = outer.read(path)
    if len(body) != record[path]["bytes"] or hashlib.sha256(body).hexdigest() != record[path]["sha256"]:
        raise ValueError(f"Backup checksum failed for {path}")
    return body


def stage(path, available):
    with ZipFile(path) as outer:
        manifest = {row["path"]: row for row in json.loads(outer.read("manifest.json"))}
        checkpoint = verified(outer, manifest, CHECKPOINT)
        with ZipFile(io.BytesIO(checkpoint)) as archive:
            ledger = json.loads(archive.read("import_ledger.json"))
            evidence = json.loads(archive.read("github_officer_evidence.json"))
        with ZipFile(io.BytesIO(verified(outer, manifest, REGISTER))) as archive:
            reports = set(archive.namelist())
    batches = {}
    for batch in range(1, 22):
        first, last = (batch - 1) * 100, batch * 100
        scoped = {key: run for key, run in ledger.items()
                  if isinstance(run.get("offset"), int) and first <= run["offset"] < last
                  and run.get("next_offset", 0) <= last}
        expected = sorted({n for run in scoped.values() for n in run["company_numbers"]})
        if len(expected) != 100 or any(not re.fullmatch(r"[A-Z0-9]{8}", n) for n in expected):
            raise ValueError(f"Incomplete or invalid offset slice for batch {batch}")
        recovered = {}
        for number in expected:
            rows = [x for x in evidence.get(number, []) if str(x.get("artifact_id")) in scoped]
            if rows:
                recovered[number] = {
                    "artifact_ids": sorted({str(x["artifact_id"]) for x in rows}),
                    "checked_through": sorted({x["checked_through"] for x in rows if x.get("checked_through")}),
                    "source_entries": len(rows),
                    "filing_rows": sum(len(x.get("filings", [])) for x in rows),
                    "checkpoint_sha256": manifest[CHECKPOINT]["sha256"],
                }
        report = f"RMC_Lead_Register_Batch_{batch}.html"
        batches[batch] = {
            "report_status": "present in source backup" if report in reports else "numbered HTML not located",
            "artifacts": [{"id": key, "offset": run["offset"], "sha256": run.get("verified_sha256"),
                           "available": key in available} for key, run in scoped.items()],
            "companies": expected,
            "archive_evidence": recovered,
            "unresolved": sorted(set(expected).difference(recovered)),
        }
    return batches


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("backup", type=Path)
    parser.add_argument("artifact_index", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    artifacts = {line.split("\t")[0] for line in args.artifact_index.read_text().splitlines()
                 if line.endswith("\tfalse")}
    data = stage(args.backup, artifacts)
    args.output.write_text(json.dumps(data, separators=(",", ":")))
    print(json.dumps({
        "batches": len(data),
        "discovered": sum(len(x["companies"]) for x in data.values()),
        "archived_evidence": sum(len(x["archive_evidence"]) for x in data.values()),
        "unresolved_company_numbers": [n for x in data.values() for n in x["unresolved"]],
        "listed_artifacts": sum(sum(a["available"] for a in x["artifacts"]) for x in data.values()),
    }))
