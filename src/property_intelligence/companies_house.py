"""Read-only Companies House client for the property intelligence worker."""

import argparse
import base64
import json
import os
import re
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

API_ROOT = "https://api.company-information.service.gov.uk"
RETRYABLE_STATUS = {429, 500, 502, 503, 504}


class CompaniesHouseClient:
    """Authenticate and pace API requests as in the RMC lead register scanner."""

    def __init__(self, api_key):
        if not api_key or not api_key.strip():
            raise ValueError("Set COMPANIES_HOUSE_API_KEY")
        token = base64.b64encode((api_key.strip() + ":").encode()).decode()
        self._headers = {"Accept": "application/json", "Authorization": "Basic " + token}
        self._last_request = float("-inf")

    def company(self, number):
        number = number.strip().upper()
        if not re.fullmatch(r"[A-Z0-9]{8}", number):
            raise ValueError("Enter the eight-character Companies House number")
        return self._get("/company/" + number)

    def search(self, name):
        if not name.strip():
            raise ValueError("Enter a company name to search")
        return self._get("/search/companies", {"q": name.strip(), "items_per_page": 20})

    def _get(self, path, params=None):
        url = API_ROOT + path
        if params:
            url += "?" + urlencode(params)
        request = Request(url, headers=self._headers)
        for attempt in range(4):
            time.sleep(max(0, self._last_request + 0.55 - time.monotonic()))
            self._last_request = time.monotonic()
            try:
                with urlopen(request, timeout=30) as response:
                    return json.load(response)
            except HTTPError as error:
                if attempt == 3 or error.code not in RETRYABLE_STATUS:
                    raise
                delay = 300 if error.code == 429 else 2**attempt
                retry_after = error.headers.get("Retry-After", "")
                if retry_after.isdecimal():
                    delay = max(delay, int(retry_after))
                time.sleep(delay)
            except (URLError, TimeoutError):
                if attempt == 3:
                    raise
                time.sleep(2**attempt)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("company_number")
    args = parser.parse_args()
    try:
        company = CompaniesHouseClient(os.getenv("COMPANIES_HOUSE_API_KEY")).company(
            args.company_number
        )
    except ValueError as error:
        parser.error(str(error))
    except HTTPError as error:
        parser.exit(1, f"Companies House returned HTTP {error.code}.\n")
    except (URLError, TimeoutError):
        parser.exit(1, "Companies House could not be reached.\n")
    if company.get("company_number") != args.company_number.strip().upper():
        parser.exit(1, "Companies House returned an unexpected company number.\n")
    print(f"Verified company profile for {company['company_number']}.")


if __name__ == "__main__":
    main()
