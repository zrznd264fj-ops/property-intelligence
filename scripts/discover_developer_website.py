"""Read search results from stdin and emit website candidates for review."""
import argparse
import json
import sys
from dataclasses import asdict

from property_intelligence.website_discovery import SearchResult, website_candidates


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("developer")
    args = parser.parse_args()
    results = [SearchResult(url=item["url"], title=item["title"]) for item in json.load(sys.stdin)]
    candidates = website_candidates(args.developer, results)
    json.dump([asdict(candidate) for candidate in candidates], sys.stdout, indent=2)
    print()


if __name__ == "__main__":
    main()
