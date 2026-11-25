"""Stage previously researched company candidates from a checked source backup."""
import argparse
import csv
import hashlib
import io
import json
import re
from zipfile import ZipFile

CHECKPOINT = "recovery-current/RMC_Coverage_Checkpoint.zip"
ACQUISITION = "recovery-current/Charm_Acquisition_Database.zip"


def verified(zip_file, manifest, name):
    data = zip_file.read(name)
    expected = manifest[name]
    if len(data) != expected["bytes"] or hashlib.sha256(data).hexdigest() != expected["sha256"]:
        raise ValueError(f"Checksum mismatch for {name}")
    return data


def stage(backup, db_path, max_candidates=2000):
    import sqlite3
    from pathlib import Path

    with ZipFile(backup) as outer:
        manifest = {item["path"]: item for item in json.loads(outer.read("manifest.json"))}
        with ZipFile(io.BytesIO(verified(outer, manifest, ACQUISITION))) as archive:
            original = archive.read("Charm_Acquisition.sqlite")
            digest = hashlib.sha256(original).hexdigest()
            if hashlib.sha256(db_path.read_bytes()).hexdigest() != digest:
                raise ValueError("The restored acquisition database differs from the backup")
        with ZipFile(io.BytesIO(verified(outer, manifest, CHECKPOINT))) as archive:
            coverage = list(csv.DictReader(io.TextIOWrapper(archive.open("coverage.csv"), encoding="utf-8-sig")))
            officer_evidence = json.loads(archive.read("github_officer_evidence.json"))
    with sqlite3.connect(Path(db_path).resolve().as_uri() + "?mode=ro&immutable=1", uri=True) as conn:
        conn.row_factory = sqlite3.Row
        snapshots = {row["company_number"]: dict(row) for row in conn.execute("SELECT * FROM companies")}
    result = {"england": [], "wales": []}
    for position, row in enumerate(coverage, 1):
        candidate = row["Company number"]
        if row["Coverage"] == "Inventory only" or not re.fullmatch(r"[0-9]{8}", candidate):
            continue
        if row["Snapshot status"] != "Active" or row["Classification"].startswith("Out of scope"):
            continue
        snap = snapshots.get(candidate)
        if snap is None or snap["company_name"] != row["Company name"]:
            continue
        expected_url = "https://find-and-update.company-information.service.gov.uk/company/" + candidate
        if snap["overview_url"] != expected_url:
            continue
        postcode = (snap["registered_office_postcode"] or "").upper()
        area = "wales" if re.match(r"CF[0-9]", postcode) else "england" if re.match(r"(RG|CB|DE|GU)[0-9]", postcode) else None
        if area is None or len(result[area]) >= max_candidates:
            continue
        archived = officer_evidence.get(candidate, [])
        citations = [
            {key: entry[key] for key in ("artifact_id", "checked_through") if key in entry}
            for entry in archived if isinstance(entry, dict)
        ]
        result[area].append([
            candidate, position, expected_url,
            json.dumps({
                "section": "companies", "payload": snap, "archive_sha256": digest,
                "coverage_csv_row": row["Snapshot row"], "prior_evidence_references": citations,
                "managed_property_status": "unresolved",
                "territory_basis": "registered office postcode for research routing only",
            }, sort_keys=True, ensure_ascii=True),
        ])
    return result


def main():
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("backup", type=Path)
    parser.add_argument("restored_db", type=Path)
    args = parser.parse_args()
    print(json.dumps(stage(args.backup, args.restored_db), separators=(",", ":")))


if __name__ == "__main__":
    main()
