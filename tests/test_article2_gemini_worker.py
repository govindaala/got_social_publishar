import ast
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKER = ROOT / "constitution_article2_gemini_worker.py"
WORKFLOW = ROOT / ".github/workflows/constitution-article2-gemini-worker.yml"

class Article2GeminiWorkerTests(unittest.TestCase):
    def test_worker_compiles_and_is_article2_only(self):
        source = WORKER.read_text(encoding="utf-8")
        ast.parse(source)
        self.assertIn('ARTICLE = "2"', source)
        self.assertIn('article_number', source)
        self.assertIn('constitution-article-2', source)

    def test_no_exa_dependency_or_external_ai_researcher(self):
        source = WORKER.read_text(encoding="utf-8")
        workflow = WORKFLOW.read_text(encoding="utf-8")
        self.assertNotIn("EXA_AI", source)
        self.assertNotIn("EXA_AI", workflow)
        self.assertIn("GEMINI_API_KEY", workflow)

    def test_article2_scope_and_article3_distinction_are_explicit(self):
        source = WORKER.read_text(encoding="utf-8")
        self.assertIn("Article 3", source)
        self.assertIn("admit into the Union", source)
        self.assertIn("establish new States", source)

    def test_tts_date_year_normalization(self):
        source = WORKER.read_text(encoding="utf-8")
        tree = ast.parse(source)
        node = next(x for x in tree.body if isinstance(x, ast.FunctionDef) and x.name == "normalize_numbers")
        namespace = {"re": re}
        exec(compile(ast.Module(body=[node], type_ignores=[]), "<tts>", "exec"), namespace)
        normalize = namespace["normalize_numbers"]
        self.assertEqual(normalize("वर्ष २०२६"), "वर्ष दो हज़ार छब्बीस")
        self.assertEqual(normalize("17 नवंबर 1949"), "सत्रह नवंबर उन्नीस सौ उनचास")

    def test_facebook_publication_is_unconditional_after_qa_approval(self):
        workflow = WORKFLOW.read_text(encoding="utf-8")
        self.assertNotIn("inputs.publish", workflow)
        self.assertIn("Publish approved Article 2 Reel to Facebook on every successful run", workflow)
        self.assertIn('result.get("qa_approved") is not True', workflow)

    def test_video_is_portrait_and_artifacts_are_retained(self):
        source = WORKER.read_text(encoding="utf-8")
        workflow = WORKFLOW.read_text(encoding="utf-8")
        self.assertIn("1080,1920", source)
        self.assertIn("actions/upload-artifact@v4", workflow)
        self.assertIn("article2_research.json", source)

if __name__ == "__main__":
    unittest.main()
