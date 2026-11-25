"""Rank website evidence returned by a search provider for manual confirmation."""

from dataclasses import dataclass
import re
from urllib.parse import urlsplit


@dataclass(frozen=True)
class SearchResult:
    url: str
    title: str


def website_candidates(developer: str, results: list[SearchResult]) -> tuple[SearchResult, ...]:
    """Return distinct HTTPS domains whose result title names the developer."""
    name = re.sub(r"[^a-z0-9]+", " ", developer.casefold()).strip()
    name = re.sub(r" (limited|ltd|plc|llp)$", "", name)
    if not name:
        return ()
    candidates = {}
    for result in results:
        try:
            url = urlsplit(result.url)
        except ValueError:
            continue
        if url.scheme != "https" or not url.hostname or url.username or url.password:
            continue
        title = re.sub(r"[^a-z0-9]+", " ", result.title.casefold()).strip()
        if f" {name} " in f" {title} ":
            candidates.setdefault(url.hostname.removeprefix("www."), result)
    return tuple(candidates.values())
