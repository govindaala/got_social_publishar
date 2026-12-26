import unittest

from source_evidence import enforce_evidence_clips


class SourceEvidenceTests(unittest.TestCase):
    def test_every_passage_is_forced_into_a_matching_unique_narration_clip(self):
        plan = {
            "asset_inventory": [
                {"asset_id": "A009", "file": "parallel-input/source_evidence/one.png"},
                {"asset_id": "A010", "file": "parallel-input/source_evidence/two.png"},
            ],
            "clips": [
                {"order": 1, "asset_id": "A001", "spoken_words": "अनुच्छेद एक भारत अर्थात इंडिया राज्यों का संघ होगा"},
                {"order": 2, "asset_id": "A002", "spoken_words": "भारत के राज्य और उनका क्षेत्र संविधान में वर्णित है"},
            ],
        }
        assets = [
            {"file": "parallel-input/source_evidence/one.png", "evidence_index": 1,
             "claim_text": "भारत अर्थात इंडिया राज्यों का संघ होगा"},
            {"file": "parallel-input/source_evidence/two.png", "evidence_index": 2,
             "claim_text": "भारत के राज्य और उनका क्षेत्र संविधान में वर्णित है"},
        ]
        result = enforce_evidence_clips(plan, assets)
        self.assertEqual(result["clips"][0]["asset_id"], "A009")
        self.assertEqual(result["clips"][1]["asset_id"], "A010")
        self.assertEqual(len(result["source_evidence_assignments"]), 2)
        self.assertEqual(result["clips"][0]["motion"], "static")

    def test_unmatched_evidence_passage_is_skipped_without_blocking_render(self):
        plan = {
            "asset_inventory": [{"asset_id": "A009", "file": "evidence.png"}],
            "clips": [{"order": 1, "asset_id": "A001", "spoken_words": "संसद की कार्यवाही"}],
        }
        assets = [{"file": "evidence.png", "evidence_index": 1,
                   "claim_text": "सर्वोच्च न्यायालय ने मूल संरचना सिद्धांत प्रतिपादित किया"}]
        result = enforce_evidence_clips(plan, assets)
        self.assertEqual(result["source_evidence_assignments"], [])
        self.assertEqual(result["clips"][0]["asset_id"], "A001")


    def test_pdf_passage_is_found_highlighted_and_rendered_with_provenance(self):
        import io
        import tempfile
        from pathlib import Path
        from unittest.mock import Mock, patch
        import fitz
        from PIL import Image
        from source_evidence import capture_evidence_passages

        doc = fitz.open()
        page = doc.new_page(width=595, height=842)
        quote = "India, that is Bharat, shall be a Union of States."
        page.insert_text((60, 100), "Article 1. " + quote, fontsize=14)
        pdf_bytes = doc.tobytes()
        doc.close()
        response = Mock()
        response.content = pdf_bytes
        response.headers = {"content-type": "application/pdf"}
        response.url = "https://example.test/constitution.pdf"
        response.raise_for_status.return_value = None
        passage = {
            "claim_text": "India that is Bharat shall be a Union of States",
            "source_url": response.url,
            "source_title": "Constitution of India",
            "exact_quote": quote,
            "locator_type": "pdf_page",
            "locator": "PDF page 1",
            "screenshot_instruction": "Highlight the exact Article 1 sentence",
        }
        with tempfile.TemporaryDirectory() as temp, patch("requests.Session.get", return_value=response):
            assets = capture_evidence_passages([passage], Path(temp))
            self.assertEqual(len(assets), 1)
            self.assertTrue(Path(assets[0]["file"]).is_file())
            self.assertEqual(assets[0]["locator"], "PDF page 1")
            with Image.open(assets[0]["file"]) as image:
                self.assertEqual(image.size, (1620, 1080))

    def test_pdf_quote_falls_back_to_other_pages_in_the_same_pdf_when_locator_is_wrong(self):
        import tempfile
        from pathlib import Path
        from unittest.mock import Mock, patch
        import fitz
        from source_evidence import capture_evidence_passages

        doc = fitz.open()
        first = doc.new_page()
        first.insert_text((60, 100), "Cover page without the requested quotation.")
        second = doc.new_page()
        quote = "Parliament may by law admit into the Union, or establish, new States."
        second.insert_text((60, 100), quote, fontsize=12)
        pdf_bytes = doc.tobytes()
        doc.close()
        response = Mock()
        response.content = pdf_bytes
        response.headers = {"content-type": "application/pdf"}
        response.url = "https://example.test/one-constitution.pdf"
        response.raise_for_status.return_value = None
        passage = {
            "claim_text": "Parliament may admit new States",
            "source_url": response.url,
            "source_title": "One Constitution PDF",
            "exact_quote": quote,
            "locator_type": "pdf_page",
            "locator": "PDF page 1",
            "screenshot_instruction": "Highlight the exact Article 2 sentence",
        }
        with tempfile.TemporaryDirectory() as temp, patch("requests.Session.get", return_value=response):
            assets = capture_evidence_passages([passage], Path(temp))
            self.assertEqual(len(assets), 1)
            self.assertIn("PDF page 2 (actual; supplied locator: PDF page 1)", assets[0]["locator"])

    def test_two_of_three_pdf_passages_are_enough_when_one_quote_is_missing(self):
        import tempfile
        from pathlib import Path
        from unittest.mock import Mock, patch
        import fitz
        from source_evidence import capture_evidence_passages

        def make_response(text, url):
            doc = fitz.open()
            page = doc.new_page()
            page.insert_text((60, 100), text, fontsize=12)
            payload = doc.tobytes()
            doc.close()
            response = Mock()
            response.content = payload
            response.headers = {"content-type": "application/pdf"}
            response.url = url
            response.raise_for_status.return_value = None
            return response

        first = make_response("India shall be a Union of States.", "https://example.test/one.pdf")
        missed = make_response("This is an unrelated page.", "https://example.test/missed.pdf")
        third = make_response("Parliament may admit new States.", "https://example.test/three.pdf")
        passages = [
            {"claim_text":"India shall be a Union of States", "source_url":first.url,
             "source_title":"Constitution", "exact_quote":"India shall be a Union of States.",
             "locator_type":"pdf_page", "locator":"PDF page 1"},
            {"claim_text":"An unrelated statement", "source_url":missed.url,
             "source_title":"Constitution", "exact_quote":"A quote not present on this page.",
             "locator_type":"pdf_page", "locator":"PDF page 1"},
            {"claim_text":"Parliament may admit new States", "source_url":third.url,
             "source_title":"Constitution", "exact_quote":"Parliament may admit new States.",
             "locator_type":"pdf_page", "locator":"PDF page 1"},
        ]
        with tempfile.TemporaryDirectory() as temp, patch(
            "requests.Session.get", side_effect=[first, missed, third]
        ):
            assets = capture_evidence_passages(passages, Path(temp))
        self.assertEqual(len(assets), 2)
        self.assertTrue(all(asset["is_source_evidence"] for asset in assets))

    def test_pdf_capture_fails_closed_when_quote_is_not_present(self):
        import tempfile
        from pathlib import Path
        from unittest.mock import Mock, patch
        import fitz
        from source_evidence import capture_evidence_passages

        doc = fitz.open()
        page = doc.new_page()
        page.insert_text((60, 100), "This page does not contain the requested evidence.")
        pdf_bytes = doc.tobytes()
        doc.close()
        response = Mock()
        response.content = pdf_bytes
        response.headers = {"content-type": "application/pdf"}
        response.url = "https://example.test/constitution.pdf"
        response.raise_for_status.return_value = None
        passage = {
            "claim_text": "An unrelated claim that is not supported",
            "source_url": response.url,
            "source_title": "Constitution of India",
            "exact_quote": "A completely different exact quotation that is absent.",
            "locator_type": "pdf_page",
            "locator": "PDF page 1",
        }
        with tempfile.TemporaryDirectory() as temp, patch("requests.Session.get", return_value=response):
            assets = capture_evidence_passages([passage], Path(temp))
            self.assertEqual(assets, [])



    def test_pdf_fetch_retries_bad_redirect_then_uses_first_valid_pdf(self):
        import tempfile
        from pathlib import Path
        from unittest.mock import Mock, patch
        import fitz
        from source_evidence import capture_evidence_passages

        doc = fitz.open()
        page = doc.new_page()
        quote = "India, that is Bharat, shall be a Union of States."
        page.insert_text((60, 100), quote, fontsize=14)
        pdf_bytes = doc.tobytes()
        doc.close()
        bad = Mock()
        bad.content = b"<html>Moved to homepage</html>"
        bad.headers = {"content-type": "text/html"}
        bad.url = "https://example.test"
        bad.raise_for_status.return_value = None
        good = Mock()
        good.content = pdf_bytes
        good.headers = {"content-type": "application/pdf"}
        good.url = "https://example.test/constitution.pdf"
        good.raise_for_status.return_value = None
        passage = {
            "claim_text": "India shall be a Union of States",
            "source_url": "https://example.test/constitution.pdf",
            "source_title": "Constitution of India",
            "exact_quote": quote,
            "locator_type": "pdf_page",
            "locator": "PDF page 1",
            "screenshot_instruction": "Highlight the exact sentence",
        }
        with tempfile.TemporaryDirectory() as temp, patch("requests.Session.get", side_effect=[bad, bad, good]) as get, patch("time.sleep"):
            assets = capture_evidence_passages([passage], Path(temp))
            self.assertEqual(len(assets), 1)
            self.assertEqual(get.call_count, 3)

    def test_official_india_code_html_redirect_is_accepted_for_exact_quote_check(self):
        from unittest.mock import Mock
        from source_evidence import _fetch_source_with_retries

        html = Mock()
        html.content = b"<html><body>Constitution text</body></html>"
        html.headers = {"content-type": "text/html; charset=utf-8"}
        html.url = "https://indiacode.gov.in"
        html.raise_for_status.return_value = None
        session = Mock()
        session.get.return_value = html

        result = _fetch_source_with_retries(
            session, "https://indiacode.gov.in/constitution.pdf", 1
        )
        self.assertIs(result, html)
        self.assertEqual(session.get.call_count, 1)

    def test_unrelated_html_redirect_is_not_accepted_as_official_constitution_source(self):
        from unittest.mock import Mock, patch
        from source_evidence import _fetch_source_with_retries

        html = Mock()
        html.content = b"<html><body>Generic page</body></html>"
        html.headers = {"content-type": "text/html"}
        html.url = "https://example.test"
        html.raise_for_status.return_value = None
        session = Mock()
        session.get.return_value = html

        with patch("time.sleep"):
            with self.assertRaisesRegex(RuntimeError, "after 3 attempts"):
                _fetch_source_with_retries(
                    session, "https://indiacode.gov.in/constitution.pdf", 1
                )
        self.assertEqual(session.get.call_count, 3)

    def test_pdf_fetch_stops_after_three_non_pdf_redirects(self):
        import tempfile
        from pathlib import Path
        from unittest.mock import Mock, patch
        from source_evidence import capture_evidence_passages

        bad = Mock()
        bad.content = b"<html>Moved to homepage</html>"
        bad.headers = {"content-type": "text/html"}
        bad.url = "https://example.test"
        bad.raise_for_status.return_value = None
        passage = {
            "claim_text": "A claim",
            "source_url": "https://example.test/constitution.pdf",
            "source_title": "Constitution of India",
            "exact_quote": "An exact quotation",
            "locator_type": "pdf_page",
            "locator": "PDF page 1",
            "screenshot_instruction": "Capture the quote",
        }
        with tempfile.TemporaryDirectory() as temp, patch("requests.Session.get", return_value=bad) as get, patch("time.sleep"):
            assets = capture_evidence_passages([passage], Path(temp))
            self.assertEqual(assets, [])
            self.assertEqual(get.call_count, 3)


    def test_html_quote_matches_across_nested_inline_nodes_and_whitespace(self):
        from source_evidence import _HTML_QUOTE_MATCH_SCRIPT, _norm
        from playwright.sync_api import sync_playwright

        quote = "भारत अर्थात इंडिया, shall be a Union of States."
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True, args=["--no-sandbox"])
            page = browser.new_page()
            try:
                page.set_content(
                    "<html><title>Official text</title><body><p>भारत अर्थात "
                    "<strong>इंडिया</strong>,&nbsp;<span>shall be</span> "
                    "a Union of States.</p></body></html>"
                )
                result = page.evaluate(_HTML_QUOTE_MATCH_SCRIPT, quote)
                self.assertTrue(result and result.get("ok"))
                highlighted = page.locator("mark").inner_text()
                self.assertEqual(_norm(highlighted), _norm(quote))
                self.assertEqual(result.get("title"), "Official text")
            finally:
                browser.close()


    def test_html_quote_matches_leaf_div_when_site_has_no_paragraph_tags(self):
        from source_evidence import _HTML_QUOTE_MATCH_SCRIPT
        from playwright.sync_api import sync_playwright

        quote = "The State shall protect the interests of weaker sections."
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True, args=["--no-sandbox"])
            page = browser.new_page()
            try:
                page.set_content(
                    "<html><body><main><div><div>The State shall protect "
                    "<strong>the interests</strong> of weaker sections.</div></div></main></body></html>"
                )
                result = page.evaluate(_HTML_QUOTE_MATCH_SCRIPT, quote)
                self.assertTrue(result and result.get("ok"))
                self.assertEqual(page.locator("mark").inner_text(), quote)
            finally:
                browser.close()


    def test_html_quote_matching_handles_decomposed_unicode(self):
        from source_evidence import _HTML_QUOTE_MATCH_SCRIPT, _norm
        from playwright.sync_api import sync_playwright

        quote = "Café shall be verified."
        decomposed = "Cafe\u0301 shall be verified."
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True, args=["--no-sandbox"])
            page = browser.new_page()
            try:
                page.set_content("<html><body><p>" + decomposed + "</p></body></html>")
                result = page.evaluate(_HTML_QUOTE_MATCH_SCRIPT, quote)
                self.assertTrue(result and result.get("ok"))
                self.assertEqual(_norm(page.locator("mark").inner_text()), _norm(quote))
            finally:
                browser.close()

    def test_html_quote_matching_does_not_accept_partial_or_changed_quote(self):
        from source_evidence import _HTML_QUOTE_MATCH_SCRIPT
        from playwright.sync_api import sync_playwright

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True, args=["--no-sandbox"])
            page = browser.new_page()
            try:
                page.set_content("<html><body><p>India shall be a Union of States.</p></body></html>")
                result = page.evaluate(_HTML_QUOTE_MATCH_SCRIPT, "India shall be a Union of Territories.")
                self.assertIsNone(result)
            finally:
                browser.close()

    def test_application_pdf_header_without_pdf_signature_is_rejected(self):
        import tempfile
        from pathlib import Path
        from unittest.mock import Mock, patch
        from source_evidence import capture_evidence_passages

        response = Mock()
        response.content = b"<html>not a PDF</html>"
        response.headers = {"content-type": "application/pdf"}
        response.url = "https://example.test/constitution.pdf"
        response.raise_for_status.return_value = None
        passage = {
            "claim_text": "A claim", "source_url": response.url,
            "source_title": "Constitution", "exact_quote": "An exact quote",
            "locator_type": "pdf_page", "locator": "PDF page 1"
        }
        with tempfile.TemporaryDirectory() as temp, patch("requests.Session.get", return_value=response):
            assets = capture_evidence_passages([passage], Path(temp))
            self.assertEqual(assets, [])


    def test_render_accepts_two_verified_captures_for_five_narrated_passages(self):
        from source_evidence import validate_evidence_asset_subset
        passages = [{"claim_text": f"claim {i}"} for i in range(5)]
        assets = [{"file": "one.png"}, {"file": "two.png"}]
        self.assertEqual(validate_evidence_asset_subset(passages, assets), assets)

    def test_render_does_not_require_two_screenshots_to_proceed(self):
        from source_evidence import validate_evidence_asset_subset
        passages = [{"claim_text": f"claim {i}"} for i in range(5)]
        assets = [{"file": "one.png"}]
        self.assertEqual(validate_evidence_asset_subset(passages, assets), assets)

    def test_render_can_proceed_without_any_screenshot_assets(self):
        from source_evidence import validate_evidence_asset_subset
        self.assertEqual(validate_evidence_asset_subset([], []), [])

    def test_render_accepts_all_when_only_one_passage_was_submitted(self):
        from source_evidence import validate_evidence_asset_subset
        passages = [{"claim_text": "single claim"}]
        assets = [{"file": "one.png"}]
        self.assertEqual(validate_evidence_asset_subset(passages, assets), assets)


if __name__ == "__main__":
    unittest.main()
