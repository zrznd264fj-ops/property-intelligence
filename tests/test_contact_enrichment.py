from datetime import date
from unittest.mock import MagicMock

import pytest

from property_intelligence.contact_enrichment import enrich_scheme_contacts


def enrich(connection):
    return enrich_scheme_contacts(
        connection,
        scheme_slug="fixture-scheme",
        developer_name="Fixture Developer",
        official_website="https://example.com",
        page_url="https://example.com/contact",
        html='<a href="mailto:development@example.com">Development</a>',
        checked_on=date(2026, 11, 25),
    )


def test_writes_contact_with_source_and_date_after_matching_developer():
    connection = MagicMock()
    cursor = connection.cursor.return_value.__enter__.return_value
    cursor.fetchone.return_value = (1,)

    contacts = enrich(connection)

    assert len(contacts) == 1
    assert cursor.execute.call_args.args[1] == ("fixture-scheme", "Fixture Developer")
    assert cursor.executemany.call_args.args[1] == [
        ("fixture-scheme", "email", "development@example.com",
         "https://example.com/contact", date(2026, 11, 25)),
    ]


def test_skips_contact_write_without_matching_verified_developer():
    connection = MagicMock()
    cursor = connection.cursor.return_value.__enter__.return_value
    cursor.fetchone.return_value = None

    with pytest.raises(ValueError, match="verified developer"):
        enrich(connection)

    cursor.executemany.assert_not_called()
