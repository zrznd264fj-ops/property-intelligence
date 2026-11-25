"""Refresh a bounded page of known RMC/RTM company profiles."""
import base64
import json
import os
import re
import time
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, Request, build_opener

import psycopg

from . import store

SOURCE = "companies-house:rmc-rtm:profiles"
AREA = "england"
SEED = "recovery:rmc:acquisition-v8"
API = "https://api.company-information.service.gov.uk/company/"


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def fetch_profile(number, key):
    if not re.fullmatch(r"[0-9A-Z]{8}", number):
        raise ValueError("Invalid company number")
    auth = base64.b64encode((key + ":").encode()).decode("ascii")
    url = API + number
    request = Request(url, headers={"Authorization": "Basic " + auth, "Accept": "application/json"})
    opener = build_opener(NoRedirect())
    for attempt in range(3):
        try:
            with opener.open(request, timeout=15) as response:
                body = response.read(262_145)
            if len(body) > 262_144 or json.loads(body).get("company_number") != number:
                raise ValueError("Unexpected company profile")
            return (f"companies:{number}", url, body)
        except HTTPError as error:
            if error.code not in (500, 502, 503, 504) or attempt == 2:
                raise
            time.sleep(2 ** attempt)


def acquire(db, key, limit):
    if not 1 <= limit <= 10:
        raise ValueError("Limit must be in 1–10")
    run = store.start_run(db, "rmc_rtm")
    try:
        scope = db.execute(
            "SELECT checkpoint FROM intelligence.coverage_scope WHERE source_id=%s AND area_code=%s",
            (SOURCE, AREA),
        ).fetchone()
        if scope is None:
            raise ValueError("Companies House coverage scope is missing")
        previous = scope[0]
        after = previous.get("after", "")
        numbers = db.execute(
            """SELECT DISTINCT external_id FROM intelligence.raw_record
               WHERE source_id=%s AND area_code=%s AND external_id LIKE 'companies:%%'
                 AND external_id > %s ORDER BY external_id LIMIT %s""",
            (SEED, AREA, "companies:" + after, limit),
        ).fetchall()
        records = []
        for (external_id,) in numbers:
            number = external_id.removeprefix("companies:")
            try:
                records.append(fetch_profile(number, key))
            except HTTPError as error:
                if error.code not in (404, 410):
                    raise
                store.event(db, run, "profile_unavailable", detail=f"{number}: HTTP {error.code}")
        with db.transaction():
            checkpoint = {"after": numbers[-1][0].removeprefix("companies:") if numbers else ""}
            store.ingest_page(db, SOURCE, AREA, previous, checkpoint, records)
            detail = f"Requested {len(numbers)}, fetched {len(records)}, unavailable {len(numbers)-len(records)}"
            store.event(db, run, "acquisition_complete", detail=detail)
            store.finish_run(db, run, "complete")
        return detail
    except Exception as error:
        status = f"HTTP {error.code}" if isinstance(error, HTTPError) else type(error).__name__
        with db.transaction():
            store.event(db, run, "acquisition_failed", detail=status)
            store.finish_run(db, run, "failed")
        raise RuntimeError(status) from None


def main():
    key, dsn = os.getenv("COMPANIES_HOUSE_API_KEY"), os.getenv("DATABASE_URL")
    if not key or not dsn:
        raise SystemExit("Companies House key or worker database secret missing.")
    try:
        ca = os.getenv("PGSSLROOTCERT")
        options = {"sslrootcert": ca} if ca else {}
        db = psycopg.connect(dsn, autocommit=True, connect_timeout=10, sslmode="verify-full", **options)
    except psycopg.Error as error:
        diagnostic = str(error).lower()
        categories = {
            "network is unreachable": "network unreachable",
            "could not translate host": "DNS lookup failed",
            "password authentication failed": "password authentication failed",
            "tenant or user not found": "pooler tenant or user mismatch",
            "certificate": "certificate validation failed",
            "timeout": "connection timed out",
        }
        category = next((label for sample, label in categories.items() if sample in diagnostic), "connection error")
        raise SystemExit(f"Companies House database connection failed ({category}).") from None
    try:
        with db:
            result = acquire(db, key, int(os.getenv("COMPANIES_HOUSE_BATCH_LIMIT", "2")))
    except RuntimeError as error:
        raise SystemExit(f"Companies House acquisition failed ({error}).") from None
    except (ValueError, psycopg.Error) as error:
        raise SystemExit(f"Companies House worker failed to start ({type(error).__name__}).") from None
    print(result)


if __name__ == "__main__":
    main()
