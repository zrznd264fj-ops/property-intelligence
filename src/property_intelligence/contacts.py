"""Extract published business contact links from a reviewed developer website."""

from dataclasses import dataclass
from datetime import date
from html.parser import HTMLParser
import re
from urllib.parse import unquote, urlsplit


_ROLE_INBOX = re.compile(
    r"(?:info|enquiries|enquiry|contact|hello|office|reception|development|"
    r"developments|land|partnerships|sales)(?:[+._-][a-z0-9]+)*",
    re.IGNORECASE,
)
_PHONE = re.compile(r"\+?[\d ()-]+", re.ASCII)


@dataclass(frozen=True)
class BusinessContact:
    kind: str
    value: str
    source_url: str
    checked_on: date


def _host(url: str) -> str:
    parsed = urlsplit(url)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("Expected an official HTTPS URL")
    return parsed.hostname.removeprefix("www.")


class _ContactLinks(HTMLParser):
    def __init__(self, source_url: str, host: str, checked_on: date):
        super().__init__()
        self.source_url = source_url
        self.host = host
        self.checked_on = checked_on
        self.contacts: set[BusinessContact] = set()

    def handle_starttag(self, tag, attrs):
        if tag != "a":
            return
        href = dict(attrs).get("href") or ""
        scheme, _, target = href.partition(":")
        value = unquote(target.split("?", 1)[0]).strip()
        if scheme.lower() == "mailto":
            inbox, _, domain = value.lower().partition("@")
            if domain != self.host or not _ROLE_INBOX.fullmatch(inbox):
                return
            self.contacts.add(BusinessContact("email", value.lower(), self.source_url, self.checked_on))
        elif scheme.lower() == "tel" and _PHONE.fullmatch(value):
            digits = re.sub(r"[^0-9]", "", value)
            if 7 <= len(digits) <= 15:
                number = ("+" if value.startswith("+") else "") + digits
                self.contacts.add(BusinessContact("phone", number, self.source_url, self.checked_on))


def extract_business_contacts(
    *, official_website: str, page_url: str, html: str, checked_on: date
) -> tuple[BusinessContact, ...]:
    """Review a known official page. Callers resolve the developer and fetch the page."""
    host = _host(official_website)
    if _host(page_url) != host:
        raise ValueError("Contact evidence must come from the reviewed official website")
    parser = _ContactLinks(page_url, host, checked_on)
    parser.feed(html)
    parser.close()
    return tuple(sorted(parser.contacts, key=lambda contact: (contact.kind, contact.value)))
