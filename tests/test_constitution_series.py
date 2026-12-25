import ast
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]

class ConstitutionSeriesContractTests(unittest.TestCase):
    def test_constitution_module_compiles(self):
        source = (ROOT / "constitution_series.py").read_text(encoding="utf-8")
        ast.parse(source)
        self.assertIn("build_article_episode", source)
        self.assertIn("followup_exa_queries", source)
        self.assertIn("CONSTITUTION_ARTICLE_1_INDEPENDENT_QA", source)

    def test_article_one_is_the_only_enabled_article(self):
        source = (ROOT / "constitution_series.py").read_text(encoding="utf-8")
        self.assertIn('if article != "1":', source)
        self.assertIn("later Articles are blocked", source)
        self.assertIn('state["article_status"] = "complete"', source)

    def test_exa_followups_are_required_for_research_gaps(self):
        source = (ROOT / "constitution_series.py").read_text(encoding="utf-8")
        self.assertIn("first_cycle = max(1, int(research.get(\"cycle\", 1)))", source)
        self.assertIn("for review_attempt in range(4):", source)
        self.assertIn("cycle = first_cycle + review_attempt", source)
        self.assertIn("if not queries:", source)
        self.assertIn("refusing to invent missing law", source)

    def test_narration_has_no_fixed_word_count_limit(self):
        source = (ROOT / "constitution_series.py").read_text(encoding="utf-8")
        self.assertNotIn("len(str(draft[\"narration\"]).split()) < 200", source)
        self.assertNotIn("shorter than 200 words", source)
        self.assertIn("There is NO fixed word limit", source)

    def test_no_unverified_source_urls_can_enter_script(self):
        source = (ROOT / "constitution_series.py").read_text(encoding="utf-8")
        self.assertIn('valid_urls = {x.get("url") for x in research.get("results", [])}', source)
        self.assertIn('if not draft["source_urls"]:', source)

    def test_political_history_is_not_loaded_by_full_pipeline(self):
        source = (ROOT / "z_image_full_pipeline.py").read_text(encoding="utf-8")
        self.assertIn("history = []  # Constitution progress is tracked separately", source)
        self.assertNotIn("history = base.load_published_history()", source)

    def test_article_completion_requires_cumulative_required_dimensions(self):
        source = (ROOT / "constitution_series.py").read_text(encoding="utf-8")
        for key in ("official_current_text", "clause_explanation", "historical_background",
                    "verified_amendment_history", "relevant_case_law", "citizen_examples",
                    "source_traceability"):
            self.assertIn(key, source)
        self.assertIn("cumulative_coverage.update", source)
        self.assertIn('draft["article_complete"] = not missing_dimensions', source)
        self.assertIn('state["draft_episode"] = None', source)

    def test_render_dimensions_are_landscape_3_2(self):
        source = (ROOT / "z_image_base_pipeline.py").read_text(encoding="utf-8")
        self.assertIn('(video.get("width"),video.get("height"))!=(1620,1080)', source)
        self.assertNotIn('!=(1080,1920)', source)

if __name__ == "__main__":
    unittest.main()
