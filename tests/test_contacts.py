from datetime import date

import pytest

from property_intelligence.contacts import extract_business_contacts


def test_extracts_unique_published_business_contacts():
    checked_on = date(2026, 11, 25)
    page = 'https://www.example.com/contact'
    contacts = extract_business_contacts(
        official_website='https://example.com',
        page_url=page,
        checked_on=checked_on,
        html='''
          <a href="mailto:Development@EXAMPLE.COM?subject=Hello">Development</a>
          <a href="mailto:development@example.com">Duplicate</a>
          <a href="mailto:jane.smith@example.com">Personal</a>
          <a href="mailto:info@other.example">Third party</a>
          <a href="tel:+44%2020%207946%200123">Office</a>
        ''',
    )
    assert [(c.kind, c.value, c.source_url, c.checked_on) for c in contacts] == [
        ('email', 'development@example.com', page, checked_on),
        ('phone', '+442079460123', page, checked_on),
    ]


def test_rejects_contact_evidence_from_another_website():
    with pytest.raises(ValueError, match='official website'):
        extract_business_contacts(
            official_website='https://example.com',
            page_url='https://example.com.other.example/contact',
            checked_on=date(2026, 11, 25),
            html='<a href="mailto:office@example.com">Office</a>',
        )
