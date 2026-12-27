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
        self.assertIn("convert_to_portrait", source)
        self.assertIn("article1_retained_draft_needs_review.json", source)
        self.assertIn("retained_for_improvement", source)

    def test_unlimited_research_retry_and_sixty_second_watchdog(self):
        source = (ROOT / "constitution_article1_edge_worker.py").read_text(encoding="utf-8")
        workflow = (ROOT / ".github/workflows/constitution-article1-edge-worker.yml").read_text(encoding="utf-8")
        self.assertIn("while True", source)
        self.assertIn("MODEL_RETRY_WITHOUT_TOTAL_LIMIT", source)
        self.assertIn("EXA_RETRY_WITHOUT_TOTAL_LIMIT", source)
        self.assertIn('MODEL_WAIT_HEARTBEAT_SECONDS: "60"', workflow)

    def test_fresh_article_one_and_facebook_only_target_are_explicit(self):
        source = (ROOT / "constitution_article1_edge_worker.py").read_text(encoding="utf-8")
        self.assertIn('article != "1"', source)
        self.assertIn('"594991824177930"', source)
        self.assertIn('"instagram":False', source.replace(" ", ""))

    def test_workflow_manual_publish_opt_in_and_artifact_retention(self):
        workflow = (ROOT / ".github/workflows/constitution-article1-edge-worker.yml").read_text(encoding="utf-8")
        self.assertIn("workflow_dispatch:", workflow)
        self.assertIn("default: false", workflow)
        self.assertIn("inputs.publish == true", workflow)
        self.assertIn("public publishing is blocked", workflow)
        self.assertIn("if: always()", workflow)
        self.assertIn("actions/upload-artifact@v4", workflow)
        self.assertIn("EXA_AI: ${{ secrets.EXA_AI }}", workflow)
        self.assertNotIn("secrets.EXA_API_KEY", workflow)
        self.assertIn("GEMINI_API_KEY: ${{ secrets.GEMINI_API_KEY }}", workflow)
        self.assertIn("GITHUB_RUN_ID: ${{ github.run_id }}", workflow.split("    steps:", 1)[0])
        series = (ROOT / "constitution_series.py").read_text(encoding="utf-8")
        self.assertIn("Git Blobs API", series)
        self.assertIn("item.get(\"git_url\")", series)
        self.assertIn("FB_TOKEN: ${{ secrets.FB_TOKEN }}", workflow)
        self.assertIn("CONSTITUTION_STATE_FILE: data/article1_edge/constitution_progress.json", workflow)
        self.assertIn("GOT_SERIES_PAGE_ISOLATION: \"true\"", workflow)
        self.assertIn("constitution-article1-edge-progress-v2", workflow)
        self.assertIn("constitution-article1-edge-checkpoints-v2", workflow)
        self.assertIn("CONSTITUTION_STATE_FILE", series)
        self.assertIn("candidate.is_absolute()", series)
        self.assertIn('".." in candidate.parts', series)
        self.assertNotIn("instagram", workflow.lower())


if __name__ == "__main__":
    unittest.main()
