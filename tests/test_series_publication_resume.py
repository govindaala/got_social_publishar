import unittest

from series_publication import choose_next_action


def registry():
    # The selector only needs ordered active IDs; production load_registry performs
    # the full official-source integrity checks before this function is called.
    return {"sequence": [
        {"id": "1", "status": "present"},
        {"id": "2", "status": "present"},
        {"id": "2A", "status": "omitted"},
        {"id": "3", "status": "present"},
        {"id": "4", "status": "present"},
    ]}


class SeriesResumeAndMultipartTests(unittest.TestCase):
    def test_qa_approved_next_article_resumes_when_publication_ledger_lags(self):
        latest = {"article_number": "2", "article_complete": True, "media_id": "fb-2"}
        progress = {
            "current_article": "3",
            "article_status": "complete",
            "completed_articles": ["1", "2", "3"],
            "episodes": [{"article": "3", "part_number": 1, "status": "qa_approved"}],
        }
        result = choose_next_action(latest, progress, registry())
        self.assertEqual(result["action"], "resume_progress")
        self.assertEqual(result["article"], "3")

    def test_published_incomplete_part_continues_same_article(self):
        latest = {
            "article_number": "3", "part_number": 1,
            "episode_id": "article-3-part-1", "article_complete": False,
            "media_id": "fb-part-1",
        }
        progress = {
            "current_article": "3", "article_status": "in_progress",
            "episodes": [{"article": "3", "part_number": 1, "status": "qa_approved"}],
        }
        result = choose_next_action(latest, progress, registry())
        self.assertEqual(result["action"], "continue_article")
        self.assertEqual(result["article"], "3")

    def test_completed_final_part_advances_to_next_active_article(self):
        latest = {
            "article_number": "3", "part_number": 3,
            "episode_id": "article-3-part-3", "article_complete": True,
            "media_id": "fb-part-3",
        }
        progress = {
            "current_article": "3", "article_status": "complete",
            "completed_articles": ["3"],
            "episodes": [{"article": "3", "part_number": 3, "status": "qa_approved"}],
        }
        result = choose_next_action(latest, progress, registry())
        self.assertEqual(result["action"], "next_article")
        self.assertEqual(result["article"], "4")

    def test_qa_completion_without_meta_media_id_never_claims_publication(self):
        progress = {
            "current_article": "3", "article_status": "complete",
            "completed_articles": ["3"],
            "episodes": [{"article": "3", "part_number": 1, "status": "qa_approved"}],
        }
        result = choose_next_action(None, progress, registry())
        self.assertEqual(result["action"], "await_publication_confirmation")
        self.assertEqual(result["article"], "3")


if __name__ == "__main__":
    unittest.main()
