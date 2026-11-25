from urllib.error import HTTPError

import pytest

from property_intelligence import companies_house


def test_profile_validates_identity_and_preserves_bytes(monkeypatch):
    raw = b'{ "company_number": "01234567" }'

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def read(self, size):
            return raw

    class Opener:
        def open(self, request, timeout):
            assert request.full_url == companies_house.API + "01234567"
            assert request.get_header("Authorization").startswith("Basic ")
            return Response()

    monkeypatch.setattr(companies_house, "build_opener", lambda *_: Opener())
    assert companies_house.fetch_profile("01234567", "fixture")[2] == raw
    with pytest.raises(ValueError):
        companies_house.fetch_profile("../other", "fixture")


def test_rate_limit_is_not_retried(monkeypatch):
    class Opener:
        calls = 0

        def open(self, request, timeout):
            self.calls += 1
            raise HTTPError(request.full_url, 429, "fixture", None, None)

    opener = Opener()
    monkeypatch.setattr(companies_house, "build_opener", lambda *_: opener)
    with pytest.raises(HTTPError, match="429"):
        companies_house.fetch_profile("01234567", "fixture")
    assert opener.calls == 1
