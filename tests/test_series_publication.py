import unittest
from series_publication import latest_published, choose_next_action

class PublicationLedgerTests(unittest.TestCase):
    def setUp(self):
        self.registry = {"sequence": [
            {"id":"1","status":"present"}, {"id":"2","status":"active"},
            {"id":"3","status":"active"}
        ]}

    def test_unpublished_render_is_not_a_publication(self):
        self.assertIsNone(latest_published({"publications": []}))

    def test_facebook_and_instagram_same_episode_are_one_resume_anchor(self):
        entries = [
            {"platform":"facebook","media_id":"fb1","run_id":"7","run_number":7,
             "published_at":"2026-12-25T10:00:00+00:00","article_number":"1","article_complete":False},
            {"platform":"instagram","media_id":"ig1","run_id":"7","run_number":7,
             "published_at":"2026-12-25T10:01:00+00:00","article_number":"1","article_complete":False},
        ]
        latest = latest_published({"publications": entries})
        self.assertEqual(latest["run_id"], "7")
        self.assertEqual(choose_next_action(latest, {"current_article":"1","completed_articles":[]}, self.registry)["action"],
                         "continue_article")

    def test_next_article_requires_both_publication_and_completed_progress(self):
        latest = {"platform":"facebook","media_id":"fb2","article_number":"1","article_complete":True}
        action = choose_next_action(latest, {"current_article":"1","completed_articles":["1"]}, self.registry)
        self.assertEqual(action["action"], "next_article")
        self.assertEqual(action["article"], "2")

    def test_unpublished_but_rendered_incomplete_part_continues_same_article(self):
        progress = {"current_article":"1","completed_articles":[],
                    "rendered_episodes":[{"article":"1","episode_id":"article-1-part-1","article_complete":False}]}
        action = choose_next_action(None, progress, self.registry)
        self.assertEqual(action["action"], "continue_article")
        self.assertEqual(action["article"], "1")

    def test_unpublished_but_rendered_complete_article_advances_to_next_article(self):
        progress = {"current_article":"1","completed_articles":["1"],
                    "rendered_episodes":[{"article":"1","episode_id":"article-1-part-2","article_complete":True}]}
        action = choose_next_action(None, progress, self.registry)
        self.assertEqual(action["action"], "next_article")
        self.assertEqual(action["article"], "2")

    def test_qa_checkpoint_without_successful_render_is_resumed_not_skipped(self):
        progress = {"current_article":"1","article_status":"complete",
                    "completed_articles":["1"],"episodes":[{"article":"1","status":"qa_approved"}]}
        action = choose_next_action(None, progress, self.registry)
        self.assertEqual(action["action"], "resume_progress")
        self.assertEqual(action["article"], "1")

    def test_manifest_cannot_override_incomplete_qa_progress(self):
        latest = {"platform":"instagram","media_id":"ig3","article_number":"1","article_complete":True}
        action = choose_next_action(latest, {"current_article":"1","completed_articles":[]}, self.registry)
        self.assertEqual(action["action"], "continue_article")

if __name__ == "__main__":
    unittest.main()
