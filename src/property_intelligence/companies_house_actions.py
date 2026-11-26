"""Run a bounded acquisition through the GitHub OIDC gateway."""
import base64
import json
import os
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, build_opener

from .companies_house import NoRedirect, fetch_profile

GATEWAY = "https://sdwjpccwyyknzebvtsvp.supabase.co/functions/v1/charm-acquire"
AUDIENCE = "charm-sdwjpccwyyknzebvtsvp-companies-house"


def request_json(url, token, data=None):
    headers = {"Authorization": "Bearer " + token}
    body = None
    if data is not None:
        headers["Content-Type"] = "application/json"
        body = json.dumps(data).encode()
    request = Request(url, data=body, headers=headers)
    try:
        with build_opener(NoRedirect()).open(request, timeout=20) as response:
            return json.load(response)
    except HTTPError as error:
        code = ""
        if url == GATEWAY:
            try:
                sqlstate = json.loads(error.read(2000)).get("code", "")
                if isinstance(sqlstate, str) and len(sqlstate) == 5 and sqlstate.isalnum():
                    code = f", SQLSTATE {sqlstate}"
            except (ValueError, AttributeError):
                pass
        raise RuntimeError(f"Gateway HTTP {error.code}{code}") from None


def process_area(token, key, area, pilot, replay=None):
    start = request_json(GATEWAY, token, {"action": "start", "data": {"pilot": pilot, "area": area, "replay_run": replay}})
    identity = {"run": start["run"], "area": area}
    try:
        records = []
        for company in start["companies"]:
            try:
                _, _, body = fetch_profile(company, key)
                records.append({
                    "company": company, "status": 200,
                    "body": base64.b64encode(body).decode("ascii"),
                })
            except HTTPError as error:
                if error.code not in (404, 410):
                    raise
                records.append({"company": company, "status": error.code})
        return request_json(GATEWAY, token, {
            "action": "finish", "data": {**identity, "records": records},
        })
    except Exception as error:
        reason = f"HTTP {error.code}" if isinstance(error, HTTPError) else type(error).__name__
        if isinstance(error, RuntimeError):
            reason = str(error)
        request_json(GATEWAY, token, {"action": "fail", "data": {**identity, "reason": reason}})
        raise RuntimeError(f"batch {start['run']} ({area}): {reason}") from None


def main():
    key = os.environ.get("COMPANIES_HOUSE_API_KEY")
    if not key:
        raise SystemExit("Companies House API key unavailable")
    try:
        token_url = os.environ["ACTIONS_ID_TOKEN_REQUEST_URL"] + "&" + urlencode({"audience": AUDIENCE})
        token = request_json(token_url, os.environ["ACTIONS_ID_TOKEN_REQUEST_TOKEN"])["value"]
        requested = os.environ.get("PILOT_AREA") or "england"
        pilot = os.environ.get("GITHUB_EVENT_NAME") == "workflow_dispatch" and requested != "checkpoint-canary"
        areas = [requested] if pilot else ["england", "wales"]
        replays = {area: os.getenv("REPLAY_" + area.upper()) for area in ("england", "wales")}
        if any(replays.values()):
            areas = [area for area, run in replays.items() if run]
        failures = []
        for area in areas:
            try:
                print(json.dumps({"area": area, **process_area(token, key, area, pilot, replays[area])}))
            except Exception as error:
                reason = f"HTTP {error.code}" if isinstance(error, HTTPError) else type(error).__name__
                if isinstance(error, RuntimeError):
                    reason = str(error)
                failures.append(f"{area}: {reason}")
        if failures:
            raise RuntimeError("; ".join(failures))
    except RuntimeError as error:
        raise SystemExit(str(error)) from None
    except Exception as error:
        raise SystemExit(f"Companies House acquisition failed ({type(error).__name__})") from None


if __name__ == "__main__":
    main()
