"""Regression checks for Gemini-only retry and resumable, stage-by-stage checkpoints."""
import ast
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
PIPELINE = ROOT / "z_image_base_pipeline.py"
WORKFLOW = ROOT / ".github/workflows/space-reels-parallel-production.yml"


def function_source(name):
    source = PIPELINE.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(PIPELINE))
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name:
            return ast.get_source_segment(source, node)
    raise AssertionError(f"Function not found: {name}")


class AutomaticReliabilityTests(unittest.TestCase):
    def test_model_retry_is_bounded_in_fixed_gemini_order(self):
        source = function_source("_generate_json")
        self.assertNotIn("while True", source)
        self.assertIn("for attempt in range(1, 4)", source)
        self.assertIn("gemini-3.5-flash-lite", PIPELINE.read_text(encoding="utf-8"))
        self.assertIn("gemini-3.5-flash", PIPELINE.read_text(encoding="utf-8"))
        self.assertIn("time.sleep(10)", source)
        self.assertIn("120000", PIPELINE.read_text(encoding="utf-8"))
        self.assertIn("All configured model routes failed", source)

    def test_constitution_research_and_episode_stages_use_durable_checkpoints(self):
        source = (ROOT / "constitution_series.py").read_text(encoding="utf-8")
        self.assertIn('base.load_checkpoint(f"constitution_article_{article}_research")', source)
        self.assertIn('base.save_checkpoint(f"constitution_article_{article}_research"', source)
        self.assertIn('base.load_checkpoint(f"constitution_article_{article}_episode")', source)
        self.assertIn('base.save_checkpoint(f"constitution_article_{article}_episode"', source)
        self.assertIn("_select_provision_from_publication_ledger", source)
        self.assertIn("load_state()", source)
        self.assertIn("save_state(state, sha)", source)


    def test_visual_plan_is_resumed_and_no_local_fallback_is_used(self):
        source = function_source("make_visual_plan")
        self.assertIn('load_checkpoint("visual_plan")', source)
        self.assertIn('save_checkpoint("visual_plan"', source)
        self.assertNotIn("_fallback_visual_plan(", source)

    def test_checkpoint_store_is_run_scoped_and_atomic(self):
        source = PIPELINE.read_text(encoding="utf-8")
        self.assertIn("GITHUB_RUN_ID", source)
        self.assertIn("temporary.replace(local)", source)
        self.assertIn("GITHUB_CHECKPOINT_BRANCH", source)

    def test_article_progress_is_persisted_only_after_independent_qa(self):
        source = (ROOT / "constitution_series.py").read_text(encoding="utf-8")
        self.assertLess(source.index('if qa["approved"] and evidence_ok'), source.index('draft["final_qa"] = {**qa, "model_used": qa_model}'))
        self.assertIn('state["episodes"].append', source)
        self.assertIn('state["article_status"] = "complete"', source)


    def test_history_branch_is_not_main(self):
        source = PIPELINE.read_text(encoding="utf-8")
        self.assertNotIn('params={"ref": "main"}', source)
        self.assertNotIn('"branch": "main"', source)

    def test_workflow_requires_only_gemini_and_exa_for_prepare(self):
        workflow = WORKFLOW.read_text(encoding="utf-8")
        prepare = workflow.split("  image-generation:", 1)[0]
        self.assertIn("GEMINI_API_KEY: ${{ secrets.GEMINI_API_KEY }}", prepare)
        self.assertNotIn("NVIDIA_API_KEY", prepare)
        self.assertIn("GITHUB_CHECKPOINT_BRANCH: constitution-series-checkpoints", prepare)
        self.assertIn("GITHUB_RUN_ID: ${{ github.run_id }}", prepare)
        self.assertNotIn("timeout-minutes: 90", prepare)

    def test_parallel_gpu_jobs_remain_independent(self):
        workflow = WORKFLOW.read_text(encoding="utf-8")
        self.assertIn("  image-generation:\n    needs: [prepare, submit-kaggle]", workflow)
        self.assertIn("  voice-generation:\n    needs: [prepare, submit-kaggle]", workflow)
        self.assertIn("  render:\n    needs: [prepare, image-generation, voice-generation]", workflow)

    def test_legacy_political_topic_flow_is_not_used(self):
        source = function_source("discover_unique_script")
        self.assertIn("build_article_episode", source)
        self.assertNotIn("choose_political_scope", source)
        constitution = (ROOT / "constitution_series.py").read_text(encoding="utf-8")
        self.assertNotIn("political satire", constitution.lower())
        self.assertIn('f"about Article {article} of the Constitution of India.', constitution)
        self.assertIn('"current_article": "1"', constitution)




if __name__ == "__main__":
    unittest.main()

