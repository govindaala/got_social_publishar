import unittest

import series_publication


class ConstitutionPublicationSkipTests(unittest.TestCase):
    def test_structured_ledger_skip_records_normalize_with_string_progress_markers(self):
        from constitution_series import _normalized_skip_numbers

        skipped = _normalized_skip_numbers(
            [{"article_number": "1", "status": "skipped_for_quality_test"}],
            ["1", "2"],
        )
        self.assertEqual(skipped, ["1", "2"])

    def test_explicit_quality_skip_advances_without_fake_media_id(self):
        registry = {"sequence": [
            {"id": "1", "status": "present"},
            {"id": "2", "status": "present"},
            {"id": "2A", "status": "omitted"},
            {"id": "3", "status": "present"},
        ]}
        progress = {
            "current_article": "1",
            "article_status": "complete",
            "completed_articles": ["1"],
        }
        decision = series_publication.choose_next_action(
            None, progress, registry, ["1"]
        )
        self.assertEqual(decision["action"], "next_article")
        self.assertEqual(decision["article"], "2")
        self.assertIn("no social publication", decision["reason"])

    def test_skip_is_rejected_without_qa_completion(self):
        registry = {"sequence": [
            {"id": "1", "status": "present"},
            {"id": "2", "status": "present"},
        ]}
        progress = {
            "current_article": "1",
            "article_status": "in_progress",
            "completed_articles": [],
        }
        with self.assertRaisesRegex(RuntimeError, "QA-complete"):
            series_publication.choose_next_action(None, progress, registry, ["1"])

    def test_no_skip_still_waits_for_real_publication_confirmation(self):
        registry = {"sequence": [{"id": "1", "status": "present"}]}
        progress = {
            "current_article": "1",
            "article_status": "complete",
            "completed_articles": ["1"],
        }
        decision = series_publication.choose_next_action(None, progress, registry)
        self.assertEqual(decision["action"], "await_publication_confirmation")


if __name__ == "__main__":
    unittest.main()
