import unittest

from research_sources import _classify_source, _public_http_url


class BrowserResearchSafetyTests(unittest.TestCase):
    def test_live_law_is_classified_as_secondary_legal_news(self):
        self.assertEqual(
            _classify_source("https://www.livelaw.in/some-case", "Case report"),
            "legal_news_secondary",
        )

    def test_wikipedia_is_classified_as_secondary_encyclopedia_not_primary(self):
        self.assertEqual(
            _classify_source("https://en.wikipedia.org/wiki/Constitution_of_India", "Constitution of India"),
            "encyclopedia_secondary_candidate",
        )
        self.assertEqual(
            _classify_source("https://hi.wikipedia.org/wiki/भारत_का_संविधान", "भारत का संविधान"),
            "encyclopedia_secondary_candidate",
        )

    def test_official_legislative_domain_is_primary_candidate_not_auto_verified(self):
        self.assertEqual(
            _classify_source("https://legislative.gov.in/constitution.pdf", "Constitution"),
            "government_primary_candidate",
        )

    def test_local_and_non_http_urls_are_blocked(self):
        self.assertFalse(_public_http_url("http://127.0.0.1/admin"))
        self.assertFalse(_public_http_url("http://localhost/"))
        self.assertFalse(_public_http_url("file:///etc/passwd"))

    def test_embedded_credentials_and_nonstandard_ports_are_blocked(self):
        self.assertFalse(_public_http_url("https://user:pass@example.com/"))
        self.assertFalse(_public_http_url("https://example.com:8443/"))


if __name__ == "__main__":
    unittest.main()
