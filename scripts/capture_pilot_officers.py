"""Read official public officer records for the three-company pilot."""

import html
import json
import re
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urljoin
from urllib.request import urlopen

BASE = "https://find-and-update.company-information.service.gov.uk"
PILOT = ("06249269", "06383456", "12606798")


def clean(markup):
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", markup)).split())


def officers(number):
    official = f"{BASE}/company/{number}/officers"
    result = []
    for page in range(1, 5):
        with urlopen(f"{official}?page={page}", timeout=12) as response:
            if response.url.split("?")[0] != official:
                raise ValueError("Unexpected Companies House redirect")
            markup = response.read(2_000_001)
        if len(markup) > 2_000_000:
            raise ValueError("Companies House officer page exceeds the pilot limit")
        source = markup.decode("utf-8")
        cards = re.split(r'<div class="appointment-\d+">', source)
        if len(cards) == 1:
            raise ValueError("Officer list could not be identified")
        for card in cards[1:]:
            status = re.search(r'id="officer-status-tag-\d+"[^>]*>([^<]+)</span>', card)
            if not status or clean(status[1]) != "Active":
                continue
            role = re.search(r'id="officer-role-\d+"[^>]*>(.*?)</dd>', card, re.S)
            name = re.search(r'id="officer-name-\d+"[^>]*>(.*?)</span>', card, re.S)
            if not role or not name:
                raise ValueError("The active officer record is incomplete")
            link = re.search(r'href="(/officers/[A-Za-z0-9_-]+/appointments)"', name[1])
            record = {"name": clean(name[1]), "role": clean(role[1]), "status": "Active"}
            if link:
                record["appointments_url"] = urljoin(BASE, link[1])
            registration = re.search(r'id="officer-registration-number-\d+"[^>]*>(.*?)</dd>', card, re.S)
            if registration:
                record["corporate_registration"] = clean(registration[1])
            result.append(record)
        if not re.search(r'rel="next"|pagination__next|id="next-page"', source):
            return {"company_number": number, "source_url": official, "active_officers": result, "pages_read": page}
    raise ValueError("Officer pagination exceeded the pilot limit")


if __name__ == "__main__":
    with ThreadPoolExecutor(max_workers=3) as pool:
        print(json.dumps(list(pool.map(officers, PILOT)), ensure_ascii=False))
