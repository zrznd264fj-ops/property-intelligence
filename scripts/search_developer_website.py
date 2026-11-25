"""Search for candidate developer websites using Brave Search."""
import argparse
from dataclasses import asdict
import json
import os
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from property_intelligence.website_discovery import SearchResult, website_candidates


def discover(developer: str, api_key: str):
    name = developer.strip()
    if not name:
        raise ValueError("A developer name is required.")
    query = urlencode({"q": name + " official website", "country": "GB", "count": 10})
    request = Request(
        "https://api.search.brave.com/res/v1/web/search?" + query,
        headers={"Accept": "application/json", "X-Subscription-Token": api_key},
    )
    with urlopen(request, timeout=15) as response:
        data = json.load(response)
    results = [
        SearchResult(url=item["url"], title=item["title"])
        for item in data.get("web", {}).get("results", [])
        if isinstance(item.get("url"), str) and isinstance(item.get("title"), str)
    ]
    return website_candidates(name, results)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("developer")
    args = parser.parse_args()
    api_key = os.environ.get("BRAVE_SEARCH_API_KEY")
    if not api_key:
        parser.error("Set BRAVE_SEARCH_API_KEY in the execution environment.")
    try:
        candidates = discover(args.developer, api_key)
    except HTTPError as error:
        parser.exit(1, f"Website search failed (HTTP {error.code}).\n")
    except (URLError, TimeoutError, ValueError):
        parser.exit(1, "Website search failed or returned invalid data.\n")
    print(json.dumps({"status": "review_required", "candidates": [
        asdict(candidate) for candidate in candidates
    ]}, indent=2))


if __name__ == "__main__":
    main()
