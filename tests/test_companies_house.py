import base64
import io
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from property_intelligence import companies_house


class CompaniesHouseTests(unittest.TestCase):
    def test_lookup_retries_and_uses_basic_auth(self):
        unavailable = HTTPError("https://example.invalid", 503, "Unavailable", {}, None)
        profile = io.BytesIO(b'{"company_number":"06249269"}')
        with patch.object(companies_house, "urlopen", side_effect=[unavailable, profile]) as request, patch.object(companies_house.time, "sleep"):
            client = companies_house.CompaniesHouseClient("fixture-key")
            self.assertEqual(client.company("06249269"), {"company_number": "06249269"})

        self.assertEqual(request.call_count, 2)
        sent = request.call_args_list[0].args[0]
        self.assertTrue(sent.full_url.endswith("/company/06249269"))
        self.assertEqual(sent.get_header("Authorization"), "Basic " + base64.b64encode(b"fixture-key:").decode())

    def test_company_number_cannot_replace_api_path(self):
        with self.assertRaisesRegex(ValueError, "eight-character"):
            companies_house.CompaniesHouseClient("fixture-key").company("../search")

    def test_missing_key_is_reported(self):
        with self.assertRaisesRegex(ValueError, "COMPANIES_HOUSE_API_KEY"):
            companies_house.CompaniesHouseClient(None)
