"""Submit a bounded and validated official London Datahub window to Supabase."""
import base64
from datetime import date
import json
import os
from urllib.error import HTTPError
from urllib.parse import quote, urlencode

from import_london import BASE, applications, fetch
from property_intelligence.companies_house_actions import AUDIENCE, GATEWAY, request_json


def main():
    token_url = os.environ["ACTIONS_ID_TOKEN_REQUEST_URL"] + "&" + urlencode({"audience": AUDIENCE})
    token = request_json(token_url, os.environ["ACTIONS_ID_TOKEN_REQUEST_TOKEN"])["value"]
    started = request_json(GATEWAY, token, {"action": "start", "data": {}})
    run = started["run"]
    try:
        source = fetch(date.fromisoformat(started["start"]), date.fromisoformat(started["end"]))
        records = applications(source)
        if len(records) > 600:
            raise ValueError("Window exceeds the 600-record ingest limit")
        rows = [
            [area, reference, BASE + "/_source/" + quote(record["id"], safe=""),
             base64.b64encode(json.dumps(record, sort_keys=True, ensure_ascii=True).encode()).decode("ascii")]
            for (area, reference), record in sorted(records.items())
        ]
        result = request_json(GATEWAY, token, {"action": "finish", "data": {"run": run, "records": rows}})
    except Exception as error:
        label = f"HTTP {error.code}" if isinstance(error, HTTPError) else type(error).__name__
        if isinstance(error, RuntimeError):
            label = str(error)
        request_json(GATEWAY, token, {"action": "fail", "data": {"run": run, "reason": label}})
        raise SystemExit(f"London Datahub run failed ({label}).") from None
    print(json.dumps(result))


if __name__ == "__main__":
    main()
