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

    def test_unmatched_evidence_passage_blocks_render_plan(self):
        plan = {
            "asset_inventory": [{"asset_id": "A009", "file": "evidence.png"}],
            "clips": [{"order": 1, "asset_id": "A001", "spoken_words": "संसद की कार्यवाही"}],
        }
        assets = [{"file": "evidence.png", "evidence_index": 1,
                   "claim_text": "सर्वोच्च न्यायालय ने मूल संरचना सिद्धांत प्रतिपादित किया"}]
        with self.assertRaises(RuntimeError):
            enforce_evidence_clips(plan, assets)


if __name__ == "__main__":
    unittest.main()
