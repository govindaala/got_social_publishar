import unittest
from constitution_series_engine import choose_next_work, make_publication_receipt, REQUIRED_DIMENSIONS

REGISTRY = [
    {"provision_id": "1", "order": 10},
    {"provision_id": "2", "order": 20},
    {"provision_id": "21A", "order": 210},
    {"provision_id": "22", "order": 220},
]

class UniversalConstitutionEngineTests(unittest.TestCase):
    def test_incomplete_article_continues_even_if_latest_video_is_published(self):
        state = {"current_article":"1", "article_status":"in_progress",
                 "episodes":[{"article":"1","status":"qa_approved"}],
                 "article_coverage":list(REQUIRED_DIMENSIONS - {"case_law"})}
        receipt = {"provision_id":"1","platforms":{"facebook":{"status":"published","media_id":"fb123"}}}
        self.assertEqual(choose_next_work(state, REGISTRY, receipt).action, "continue_provision")

    def test_complete_article_advances_by_verified_registry_order(self):
        state = {"current_article":"1","article_status":"complete",
                 "episodes":[{"article":"1","status":"qa_approved"}],
                 "article_coverage":list(REQUIRED_DIMENSIONS),"remaining_learning_objectives":[]}
        receipt = {"provision_id":"1","platforms":{"instagram":{"status":"published","media_id":"ig123"}}}
        result = choose_next_work(state, REGISTRY, receipt)
        self.assertEqual((result.provision_id,result.action),("2","start_next_provision"))

    def test_inserted_article_is_respected_from_registry_order(self):
        state = {"current_article":"21A","article_status":"complete",
                 "episodes":[{"article":"21A","status":"qa_approved"}],
                 "article_coverage":list(REQUIRED_DIMENSIONS),"remaining_learning_objectives":[]}
        self.assertEqual(choose_next_work(state, REGISTRY).provision_id,"22")

    def test_render_only_or_unpublished_artifact_never_advances(self):
        state = {"current_article":"1","article_status":"complete",
                 "episodes":[{"article":"1","status":"qa_approved"}],
                 "article_coverage":list(REQUIRED_DIMENSIONS),"remaining_learning_objectives":[]}
        receipt = {"provision_id":"1","platforms":{"facebook":{"status":"rendered","media_id":None}}}
        with self.assertRaises(ValueError):
            choose_next_work(state, REGISTRY, receipt)

    def test_receipt_requires_platform_media_id(self):
        with self.assertRaises(ValueError):
            make_publication_receipt({"article_number":"1"})

if __name__ == "__main__":
    unittest.main()
