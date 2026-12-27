import ast
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class Article1EdgeWorkerContract(unittest.TestCase):
    def test_worker_compiles_and_uses_edge_tts_and_original_media(self):
        source = (ROOT / "constitution_article1_edge_worker.py").read_text(encoding="utf-8")
        ast.parse(source)
        self.assertIn("edge_tts.Communicate", source)
        self.assertIn("hi-IN-MadhurNeural", source)
        self.assertIn("collect_media_for_scenes", source)
        self.assertIn("base.render", source)
        self.assertIn("no_synthetic_fallback", source)

    def test_worker_has_no_kaggle_chatterbox_dependency(self):
        source = (ROOT / "constitution_article1_edge_worker.py").read_text(encoding="utf-8").lower()
        self.assertNotIn("kaggle", source)
        self.assertNotIn("chatterbox", source)

    def test_fresh_article_one_and_facebook_only_target_are_explicit(self):
        source = (ROOT / "constitution_article1_edge_worker.py").read_text(encoding="utf-8")
        self.assertIn('article != "1"', source)
        self.assertIn('"594991824177930"', source)
        self.assertIn('"instagram":False', source.replace(" ", ""))

    def test_workflow_is_manual_facebook_opt_in_and_preserves_outputs(self):
        source = (ROOT / ".github/workflows/constitution-article1-edge-worker.yml").read_text(encoding="utf-8")
        self.assertIn("workflow_dispatch:", source)
        self.assertIn("default: false", source)
        self.assertIn("inputs.publish == true", source)
        self.assertIn("if: always()", source)
        self.assertIn("actions/upload-artifact@v4", source)
        self.assertIn("edge-tts", source)
        self.assertNotIn("kaggle", source.lower())
        self.assertNotIn("chatterbox", source.lower())


if __name__ == "__main__":
    unittest.main()
