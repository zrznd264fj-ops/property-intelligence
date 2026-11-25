"""Persist published contact evidence for a verified developer."""

from datetime import date

from psycopg import Connection

from .contacts import BusinessContact, extract_business_contacts


def enrich_scheme_contacts(
    connection: Connection,
    *,
    scheme_slug: str,
    developer_name: str,
    official_website: str,
    page_url: str,
    html: str,
    checked_on: date,
) -> tuple[BusinessContact, ...]:
    """Store contacts from a reviewed official page for the expected developer."""
    contacts = extract_business_contacts(
        official_website=official_website,
        page_url=page_url,
        html=html,
        checked_on=checked_on,
    )
    with connection.transaction(), connection.cursor() as cursor:
        cursor.execute(
            """
            select 1 from intelligence.planning_scheme
            where slug = %s and developer_name = %s and developer_verified
            for update
            """,
            (scheme_slug, developer_name),
        )
        if cursor.fetchone() is None:
            raise ValueError("The scheme does not have the expected verified developer.")

        cursor.executemany(
            """
            insert into intelligence.planning_scheme_contact
                (scheme_slug, kind, value, source_url, checked_on)
            values (%s, %s, %s, %s, %s)
            on conflict (scheme_slug, kind, value, source_url)
            do update set checked_on = greatest(
                planning_scheme_contact.checked_on, excluded.checked_on
            )
            """,
            [
                (scheme_slug, c.kind, c.value, c.source_url, c.checked_on)
                for c in contacts
            ],
        )
    return contacts
