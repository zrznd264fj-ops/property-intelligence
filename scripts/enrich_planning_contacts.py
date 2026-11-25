"""Fetch a reviewed official contact page and save evidence for a verified scheme.

Run from the repository root after installing the package:
    python scripts/enrich_planning_contacts.py SCHEME DEVELOPER WEBSITE CONTACT_PAGE

Set PROPERTY_INTELLIGENCE_DATABASE_URL in the execution environment.
"""

import argparse
import os
from urllib.request import HTTPRedirectHandler, Request, build_opener
from zoneinfo import ZoneInfo
from datetime import datetime

import psycopg

from property_intelligence.contact_enrichment import enrich_scheme_contacts
from property_intelligence.contacts import _host


MAX_PAGE_BYTES = 2_000_000


class SameWebsiteRedirects(HTTPRedirectHandler):
    def __init__(self, website):
        self.host = _host(website)

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if _host(newurl) != self.host:
            raise ValueError("The contact page redirected away from the reviewed website.")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch_contact_page(website, page_url):
    if _host(website) != _host(page_url):
        raise ValueError("The contact page must be on the reviewed official website.")
    opener = build_opener(SameWebsiteRedirects(website))
    request = Request(page_url, headers={"Accept": "text/html"})
    with opener.open(request, timeout=20) as response:
        if response.headers.get_content_type() not in {"text/html", "application/xhtml+xml"}:
            raise ValueError("The reviewed contact page did not return HTML.")
        body = response.read(MAX_PAGE_BYTES + 1)
        if len(body) > MAX_PAGE_BYTES:
            raise ValueError("The contact page exceeds the supported size.")
        return response.url, body.decode(response.headers.get_content_charset() or "utf-8", errors="replace")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scheme")
    parser.add_argument("developer")
    parser.add_argument("website")
    parser.add_argument("contact_page")
    args = parser.parse_args()
    database_url = os.environ.get("PROPERTY_INTELLIGENCE_DATABASE_URL")
    if not database_url:
        parser.error("Set PROPERTY_INTELLIGENCE_DATABASE_URL before running this command.")

    page_url, html = fetch_contact_page(args.website, args.contact_page)
    with psycopg.connect(database_url, connect_timeout=10) as connection:
        contacts = enrich_scheme_contacts(
            connection,
            scheme_slug=args.scheme,
            developer_name=args.developer,
            official_website=args.website,
            page_url=page_url,
            html=html,
            checked_on=datetime.now(ZoneInfo("Europe/London")).date(),
        )
    print(f"Contacts found: {len(contacts)}")


if __name__ == "__main__":
    main()
