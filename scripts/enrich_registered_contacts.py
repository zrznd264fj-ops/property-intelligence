"""Enrich verified planning schemes from the confirmed website register."""

from datetime import datetime
import os
from urllib.error import URLError
from zoneinfo import ZoneInfo

import psycopg

from enrich_planning_contacts import fetch_contact_page
from property_intelligence.contact_enrichment import enrich_scheme_contacts


def main():
    database_url = os.environ.get("PROPERTY_INTELLIGENCE_DATABASE_URL")
    if not database_url:
        raise SystemExit("Set PROPERTY_INTELLIGENCE_DATABASE_URL.")
    checked_on = datetime.now(ZoneInfo("Europe/London")).date()
    pages = {}
    failed = 0
    with psycopg.connect(database_url, connect_timeout=10, autocommit=True) as connection:
        rows = connection.execute(
            """
            select slug, developer_name, official_website, contact_page_url
            from intelligence.planning_website_queue
            where status = 'ready'
            order by developer_name, slug
            """
        ).fetchall()
        for slug, developer, website, contact_page in rows:
            key = (website, contact_page)
            if key not in pages:
                try:
                    pages[key] = fetch_contact_page(website, contact_page)
                except (OSError, URLError, ValueError) as error:
                    print(f"Contact page failed for {slug}: {type(error).__name__}")
                    pages[key] = None
            if pages[key] is None:
                failed += 1
                continue
            page_url, html = pages[key]
            try:
                enrich_scheme_contacts(
                    connection, scheme_slug=slug, developer_name=developer,
                    official_website=website, page_url=page_url, html=html,
                    checked_on=checked_on,
                )
            except (ValueError, psycopg.Error) as error:
                print(f"Contact enrichment failed for {slug}: {type(error).__name__}")
                failed += 1
    print(f"Processed {len(rows)} ready schemes. Failed: {failed}.")
    return bool(failed)


if __name__ == "__main__":
    raise SystemExit(main())
