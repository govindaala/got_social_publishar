import unittest

from series_publication import choose_next_action


class ConstitutionPublicationSequenceTests(unittest.TestCase):
    def setUp(self):
        self.registry = {
            "sequence": [
                {"id": "1", "status": "present"},
                {"id": "2A", "status": "omitted"},
                {"id": "3", "status": "active"},
                {"id": "21A", "status": "active"},
            ]
        }
        self.progress = {
            "current_article": "1",
            "article_status": "complete",
            "completed_articles": ["1"],
        }

    def test_omitted_article_is_skipped_using_registry_order_not_integer_increment(self):
        latest = {"article_number": "1", "article_complete": True, "media_id": "fb-123", "platform": "facebook"}
        decision = choose_next_action(latest, self.progress, self.registry)
        self.assertEqual(decision["action"], "next_article")
        self.assertEqual(decision["article"], "3")

    def test_qa_completion_without_confirmed_publication_does_not_advance(self):
        decision = choose_next_action(None, self.progress, self.registry)
        self.assertEqual(decision["action"], "await_publication_confirmation")
        self.assertEqual(decision["article"], "1")

    def test_published_but_incomplete_article_continues_same_article(self):
        latest = {"article_number": "1", "article_complete": False, "media_id": "fb-123", "platform": "facebook"}
        decision = choose_next_action(latest, self.progress, self.registry)
        self.assertEqual(decision["action"], "continue_article")
        self.assertEqual(decision["article"], "1")

    def test_registry_order_can_select_inserted_article_without_numeric_math(self):
        registry = {"sequence": [{"id": "21", "status": "active"}, {"id": "21A", "status": "active"}, {"id": "22", "status": "active"}]}
        progress = {"current_article": "21A", "article_status": "complete", "completed_articles": ["21A"]}
        latest = {"article_number": "21A", "article_complete": True, "media_id": "fb-456", "platform": "facebook"}
        decision = choose_next_action(latest, progress, registry)
        self.assertEqual(decision["article"], "22")


if __name__ == "__main__":
    unittest.main()
