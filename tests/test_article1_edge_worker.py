import ast
import re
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
        self.assertIn('f"{article_prefix}_retained_draft_needs_review.json"', source)
        self.assertIn("retained_for_improvement", source)

    def test_research_and_gemini_retries_are_bounded_sequentially(self):
        source = (ROOT / "constitution_article1_edge_worker.py").read_text(encoding="utf-8")
        base = (ROOT / "z_image_base_pipeline.py").read_text(encoding="utf-8")
        series = (ROOT / "constitution_series.py").read_text(encoding="utf-8")
        workflow = (ROOT / ".github/workflows/constitution-article1-edge-worker.yml").read_text(encoding="utf-8")
        self.assertNotIn("_generate_json_forever", source)
        self.assertNotIn("_exa_search_forever", source)
        self.assertIn("for attempt in range(1, 4)", base)
        self.assertIn("time.sleep(10)", base)
        self.assertIn("for attempt in range(1, 4)", series)
        self.assertIn('MODEL_WAIT_HEARTBEAT_SECONDS: "60"', workflow)


    def test_media_planner_splits_narration_into_at_most_three_lossless_batches(self):
        source = (ROOT / "constitution_article1_edge_worker.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        function = next(node for node in tree.body
                        if isinstance(node, ast.FunctionDef)
                        and node.name == "_split_narration_into_batches")
        namespace = {"re": __import__("re"), "ValueError": ValueError, "RuntimeError": RuntimeError}
        exec(compile(ast.Module(body=[function], type_ignores=[]),
                     "<media-batcher>", "exec"), namespace)
        splitter = namespace["_split_narration_into_batches"]
        narration = "पहला वाक्य। दूसरा वाक्य। तीसरा वाक्य। चौथा वाक्य। पाँचवाँ वाक्य।"
        batches = splitter(narration, 3)
        self.assertLessEqual(len(batches), 3)
        self.assertEqual(" ".join(batches), narration)
        self.assertIn("at most three balanced", source)
        self.assertIn("COMPACT VERIFIED SOURCE DIGEST", source)
        self.assertIn("ARTICLE1_SOURCE_MEDIA_PLAN_", source)

    def test_constitution_gemini_evidence_is_batched_and_full_archive_retained(self):
        source = (ROOT / "constitution_series.py").read_text(encoding="utf-8")
        self.assertIn("def _build_gemini_evidence_digest", source)
        self.assertIn("groups = [records[i::3]", source)
        self.assertIn("CONSTITUTION_GEMINI_EVIDENCE_BATCH_COMPLETE", source)
        self.assertIn("full source archive remains in checkpoint", source)
        self.assertIn("gemini_evidence_digest", source)
        self.assertNotIn('SOURCES AND CURRENT GAPS:\\n" + json.dumps(research, ensure_ascii=False)', source)

    def test_claim_batches_are_lossless_bounded_and_source_scoped(self):
        source = (ROOT / "constitution_series.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        node = next(n for n in tree.body if isinstance(n, ast.FunctionDef)
                    and n.name == "_build_claim_validation_batches")
        namespace = {"re": __import__("re"), "ValueError": ValueError, "RuntimeError": RuntimeError}
        exec(compile(ast.Module(body=[node], type_ignores=[]), "<claim-batcher>", "exec"), namespace)
        draft = {"narration": "पहला दावा। दूसरा दावा। तीसरा दावा। चौथा दावा। पाँचवाँ दावा।",
                 "evidence_passages": [
                   {"claim_text": "पहला दावा", "source_url": "https://law.gov.in/a"},
                   {"claim_text": "तीसरा दावा", "source_url": "https://law.gov.in/b"}]}
        research = {"results": [
          {"url": "https://law.gov.in/a", "title": "A", "text": "A evidence " * 400},
          {"url": "https://law.gov.in/b", "title": "B", "text": "B evidence " * 400},
          {"url": "https://irrelevant.example/x", "title": "X", "text": "irrelevant"}]}
        batches = namespace["_build_claim_validation_batches"](draft, research, 4)
        claims = [c for b in batches for c in b["claims"]]
        self.assertEqual(len(claims), 5)
        self.assertEqual(len({c["claim_id"] for c in claims}), 5)
        self.assertTrue(all(len(b["claims"]) <= 4 for b in batches))
        self.assertEqual({e["url"] for b in batches for e in b["relevant_evidence"]},
                         {"https://law.gov.in/a", "https://law.gov.in/b"})
        self.assertTrue(all(len(e["retrieved_text_excerpt"]) <= 2400
                            for b in batches for e in b["relevant_evidence"]))

    def test_claim_qa_missing_findings_remain_open_warnings(self):
        source = (ROOT / "constitution_series.py").read_text(encoding="utf-8")
        self.assertIn("Missing batch finding; preserved as an open review item.", source)
        self.assertIn("Missing passage finding; retained for follow-up, not treated as false.", source)
        self.assertIn("CONSTITUTION_QA_CLAIM_BATCH_START", source)
        self.assertIn("CONSTITUTION_QA_CLAIM_BATCH_COMPLETE", source)
        self.assertIn("_run_batched_claim_qa(draft, research, article, qa_cycle)", source)

    def test_fresh_article_one_and_facebook_only_target_are_explicit(self):
        source = (ROOT / "constitution_article1_edge_worker.py").read_text(encoding="utf-8")
        self.assertNotIn('article != "1"', source)
        self.assertIn('"594991824177930"', source)
        self.assertIn('"instagram":False', source.replace(" ", ""))

    def test_workflow_manual_publish_opt_in_and_artifact_retention(self):
        workflow = (ROOT / ".github/workflows/constitution-article1-edge-worker.yml").read_text(encoding="utf-8")
        self.assertIn("workflow_dispatch:", workflow)
        self.assertIn("default: false", workflow)
        self.assertIn("inputs.publish == true", workflow)
        self.assertIn("No complete Constitution script artifact exists; Facebook publishing is impossible.", workflow)
        self.assertIn("Final MP4 missing or too small; Facebook upload refused.", workflow)
        self.assertIn("ARTICLE1_QA_WARNING_ONLY", workflow)
        self.assertNotIn('raise SystemExit("Article 1 QA approval is absent', workflow)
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


    def test_claim_qa_uses_article_context_and_preserves_noncritical_gaps(self):
        source = (ROOT / "constitution_series.py").read_text(encoding="utf-8")
        self.assertIn('"article_context": {"title":', source)
        self.assertIn('"narrative_opening":', source)
        self.assertIn('"narrative_closing":', source)
        self.assertIn('"narrative_context": context', source)
        self.assertIn("Judge the meaning and intended point of the whole passage", source)
        self.assertIn("A wording/phrase/line mismatch alone is NEVER a defect", source)
        self.assertIn("NEEDS_REVIEW is a preserved open item, not a rejection", source)
        self.assertIn("supported_with_open_review_items", source)
        self.assertIn("CONSTITUTION_EVIDENCE_GAPS_PRESERVED", source)


    def test_research_gate_allows_bill_statement_and_act_commencement_dates(self):
        source = (ROOT / "constitution_series.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        node = next(n for n in tree.body if isinstance(n, ast.FunctionDef)
                    and n.name == "_research_review_decision")
        namespace = {"re": __import__("re")}
        exec(compile(ast.Module(body=[node], type_ignores=[]),
                     "<research-review-decision>", "exec"), namespace)
        review = {
            "research_complete": True,
            "verified_claims": [{
                "claim": "India, that is Bharat, shall be a Union of States.",
                "exact_support": "India, that is Bharat, shall be a Union of States.",
                "source_url": "https://www.legislative.gov.in/constitution.pdf"
            }],
            "gaps": [],
            "contradictions": [
                "Statement of Objects and Reasons for the Constitution (Seventh Amendment) Bill, 1956 referenced October 1, 1956, whereas Section 1(2) of the Constitution (Seventh Amendment) Act, 1956 specified November 1, 1956 as the commencement date."
            ]
        }
        research = {"results": [{
            "url": "https://www.legislative.gov.in/constitution.pdf",
            "text": "India, that is Bharat, shall be a Union of States."
        }]}
        ready, warnings, blockers = namespace["_research_review_decision"](review, research, "1")
        self.assertTrue(ready)
        self.assertEqual(len(warnings), 1)
        self.assertEqual(warnings[0]["type"], "reviewer_contradiction_to_check")
        self.assertEqual(blockers, [])

    def test_research_gate_records_material_contradictions_as_warnings(self):
        source = (ROOT / "constitution_series.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        node = next(n for n in tree.body if isinstance(n, ast.FunctionDef)
                    and n.name == "_research_review_decision")
        namespace = {"re": __import__("re")}
        exec(compile(ast.Module(body=[node], type_ignores=[]),
                     "<research-review-decision>", "exec"), namespace)
        review = {
            "research_complete": True,
            "verified_claims": [{
                "claim": "India, that is Bharat, shall be a Union of States.",
                "exact_support": "India, that is Bharat, shall be a Union of States.",
                "source_url": "https://www.legislative.gov.in/constitution.pdf"
            }],
            "gaps": ["The official current text of Article 1 is missing."],
            "contradictions": ["The source says Article 1(1) names India as a Union of Territories."]
        }
        research = {"results": [{
            "url": "https://www.legislative.gov.in/constitution.pdf",
            "text": "India, that is Bharat, shall be a Union of States."
        }]}
        ready, warnings, blockers = namespace["_research_review_decision"](review, research, "1")
        self.assertTrue(ready)
        self.assertEqual(len(warnings), 2)
        self.assertEqual(blockers, [])

    def test_research_gate_preserves_noncritical_extraction_gaps_as_warnings(self):
        source = (ROOT / "constitution_series.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        node = next(n for n in tree.body if isinstance(n, ast.FunctionDef)
                    and n.name == "_research_review_decision")
        namespace = {"re": __import__("re")}
        exec(compile(ast.Module(body=[node], type_ignores=[]),
                     "<research-review-decision>", "exec"), namespace)
        review = {
            "research_complete": True,
            "verified_claims": [{
                "claim": "India, that is Bharat, shall be a Union of States.",
                "exact_support": "India, that is Bharat, shall be a Union of States.",
                "source_url": "https://www.legislative.gov.in/constitution.pdf"
            }],
            "gaps": ["Some judgment PDF text is truncated due to extraction limits."],
            "contradictions": []
        }
        research = {"results": [{
            "url": "https://www.legislative.gov.in/constitution.pdf",
            "text": "India, that is Bharat, shall be a Union of States."
        }]}
        ready, warnings, blockers = namespace["_research_review_decision"](review, research, "1")
        self.assertTrue(ready)
        self.assertEqual(len(warnings), 1)
        self.assertEqual(blockers, [])

    def test_research_gate_finds_official_article_text_anywhere_in_research_corpus(self):
        source = (ROOT / "constitution_series.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        node = next(n for n in tree.body if isinstance(n, ast.FunctionDef)
                    and n.name == "_research_review_decision")
        namespace = {"re": __import__("re")}
        exec(compile(ast.Module(body=[node], type_ignores=[]),
                     "<research-review-decision>", "exec"), namespace)
        review = {
            "research_complete": True,
            "verified_claims": [{
                "claim": "Article 1(1) states India is a Union of States.",
                "source_url": "https://dearcolleague.in/constitution/article/1"
            }],
            "gaps": [],
            "contradictions": []
        }
        research = {"results": [
            {
                "url": "https://www.indiacode.nic.in/bitstream/123456789/15240/1/constitution_of_india.pdf",
                "text": "PART I THE UNION AND ITS TERRITORY 1. (1) India, that is Bharat, shall be a Union of States."
            }
        ]}
        ready, warnings, blockers = namespace["_research_review_decision"](review, research, "1")
        self.assertTrue(ready)
        self.assertEqual(warnings, [])
        self.assertEqual(blockers, [])


    def test_research_review_never_blocks_on_missing_primary_text_or_incomplete_review(self):
        source = (ROOT / "constitution_series.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        node = next(n for n in tree.body if isinstance(n, ast.FunctionDef)
                    and n.name == "_research_review_decision")
        namespace = {}
        exec(compile(ast.Module(body=[node], type_ignores=[]),
                     "<research-review-decision>", "exec"), namespace)
        ready, warnings, blockers = namespace["_research_review_decision"](
            {"research_complete": False, "gaps": ["source extraction failed"],
             "contradictions": ["reviewer flagged a conflict"]},
            {"results": []}, "1")
        self.assertTrue(ready)
        self.assertGreaterEqual(len(warnings), 3)
        self.assertEqual(blockers, [])

    def test_worker_media_gaps_are_warning_only(self):
        source = (ROOT / "constitution_article1_edge_worker.py").read_text(encoding="utf-8")
        self.assertIn("original_media_not_found", source)
        self.assertIn("partial_original_media", source)
        self.assertIn('record_worker_warning("media_collection_failed"', source)
        self.assertNotIn('raise RuntimeError("No original source media retrieved', source)
        self.assertNotIn('raise RuntimeError("Original source media missing for shots:', source)

    def test_media_plan_schema_uses_original_source_search_fallback(self):
        source = (ROOT / "constitution_article1_edge_worker.py").read_text(encoding="utf-8")
        self.assertIn('record_worker_warning("media_plan_schema"', source)
        self.assertIn('record_worker_warning("media_plan_model_unavailable"', source)
        self.assertIn('record_worker_warning("media_shot_schema"', source)
        self.assertIn('record_worker_warning("media_shot_invalid"', source)
        self.assertNotIn("did not contain scenes.", source)
        self.assertNotIn("has no shots.", source)

    def test_malformed_draft_and_empty_narration_are_retained_as_partial_results(self):
        series = (ROOT / "constitution_series.py").read_text(encoding="utf-8")
        worker = (ROOT / "constitution_article1_edge_worker.py").read_text(encoding="utf-8")
        self.assertIn('episode_draft_schema', series)
        self.assertIn('qa_no_claims', series)
        self.assertIn('narration_missing', worker)
        self.assertIn('draft_retained_incomplete', worker)
        self.assertIn('f"{article_prefix}_retained_draft_needs_review.json"', worker)

    def test_unapproved_qa_is_recorded_as_retained_not_approved(self):
        source = (ROOT / "constitution_series.py").read_text(encoding="utf-8")
        self.assertIn('qa_ledger_status = "qa_approved" if draft["final_qa"].get("approved") is True else "retained_with_warnings"', source)
        self.assertIn('"status": qa_ledger_status', source)
        self.assertIn('QA_STATUS:', source)

    def test_qa_exhaustion_retains_draft_instead_of_raising(self):
        source = (ROOT / "constitution_series.py").read_text(encoding="utf-8")
        self.assertIn('_record_validation_warning("qa_correction_limit_reached"', source)
        self.assertIn('"retained_with_warnings"', source)
        self.assertNotIn('raise RuntimeError(f"Article {article} failed after {max_correction_rounds}', source)


class Article1PipelineWarningOnlyRegression(unittest.TestCase):
    def test_missing_original_media_does_not_return_before_tts_and_render(self):
        source = (ROOT / "constitution_article1_edge_worker.py").read_text(encoding="utf-8")
        start = source.index('if not media:')
        end = source.index('missing=[]', start)
        block = source[start:end]
        self.assertIn("original_media_not_found", block)
        self.assertNotIn("return", block)
        self.assertIn("video = base.render(script, media, audio)", source)
        self.assertIn("convert_to_portrait(video)", source)

    def test_research_review_decision_is_warning_only(self):
        source = (ROOT / "constitution_series.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        node = next(n for n in tree.body if isinstance(n, ast.FunctionDef)
                    and n.name == "_research_review_decision")
        namespace = {}
        exec(compile(ast.Module(body=[node], type_ignores=[]),
                     "<research-review-decision>", "exec"), namespace)
        ready, warnings, blockers = namespace["_research_review_decision"](
            {"research_complete": False, "gaps": ["missing source"], "contradictions": ["conflict"]},
            {"results": []}, "1"
        )
        self.assertTrue(ready)
        self.assertGreaterEqual(len(warnings), 3)
        self.assertEqual(blockers, [])


class Article1RecoveredDraftRenderRegression(unittest.TestCase):
    def test_bounded_model_failure_recovery_does_not_return_before_render(self):
        source = (ROOT / "constitution_article1_edge_worker.py").read_text(encoding="utf-8")
        start = source.index("except Exception as exc:", source.index("def run():"))
        end = source.index('article = str(script.get("article_number")', start)
        recovery = source[start:end]
        self.assertIn('base.load_checkpoint(f"constitution_article_{requested_article}_episode")', recovery)
        self.assertIn("constitution_article_{requested_article}_content_v", recovery)
        self.assertIn("draft_recovered_after_model_failure", recovery)
        self.assertIn("CONTINUING_TO_RENDER", recovery)
        self.assertNotIn("return", recovery)
        self.assertIn("asyncio.run(make_edge_voice", source)
        self.assertIn("video = base.render(script, media, audio)", source)
        self.assertIn("video = convert_to_portrait(video)", source)

    def test_recovery_covers_upstream_exceptions_but_requires_narration(self):
        source = (ROOT / "constitution_article1_edge_worker.py").read_text(encoding="utf-8")
        start = source.index("except Exception as exc:", source.index("def run():"))
        end = source.index('article = str(script.get("article_number")', start)
        recovery = source[start:end]
        self.assertIn('if not str(script.get("narration") or "").strip():', recovery)
        self.assertIn("raise RuntimeError(", recovery)
        self.assertIn("draft_recovered_after_model_failure", recovery)
        self.assertNotIn('if "failed after" not in str(exc).lower():', recovery)

    def test_hindi_speech_text_normalizes_dates_years_ordinals_ranges_and_devanagari_digits(self):
        source = (ROOT / "constitution_article1_edge_worker.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        names = {"_HINDI_SMALL_NUMBERS", "hindi_number_to_words", "hindi_year_to_words",
                 "normalize_hindi_tts_numbers", "hindi_speech_text"}
        nodes = [
            node for node in tree.body
            if (isinstance(node, ast.FunctionDef) and node.name in names)
            or (isinstance(node, ast.Assign) and any(
                isinstance(target, ast.Name) and target.id == "_HINDI_SMALL_NUMBERS"
                for target in node.targets))
        ]
        namespace = {"re": re}
        exec(compile(ast.Module(body=nodes, type_ignores=[]), "<hindi-speech>", "exec"), namespace)
        normalize = namespace["normalize_hindi_tts_numbers"]
        speak = namespace["hindi_speech_text"]
        self.assertEqual(normalize("17 नवंबर 1949"), "सत्रह नवंबर उन्नीस सौ उनचास")
        self.assertEqual(normalize("1993"), "उन्नीस सौ तिरानवे")
        self.assertEqual(normalize("35वाँ संशोधन"), "पैंतीसवाँ संशोधन")
        self.assertEqual(normalize("अनुच्छेद 2A"), "अनुच्छेद दो ए")
        self.assertEqual(normalize("धारा 1–5"), "धारा एक से पाँच")
        self.assertEqual(normalize("17/11/1949"), "सत्रह नवंबर उन्नीस सौ उनचास")
        self.assertEqual(normalize("वर्ष २०२६"), "वर्ष दो हज़ार छब्बीस")
        self.assertEqual(speak("26/11/1949"), "छब्बीस नवंबर उन्नीस सौ उनचास")

    def test_edge_tts_uses_bounded_timeout_and_retries(self):
        source = (ROOT / "constitution_article1_edge_worker.py").read_text(encoding="utf-8")
        start = source.index("async def make_edge_voice(")
        end = source.index("def convert_to_portrait(", start)
        tts = source[start:end]
        self.assertIn("asyncio.wait_for(", tts)
        self.assertIn("timeout=180", tts)
        self.assertIn("for attempt in range(1, 4)", tts)
        self.assertIn("await asyncio.sleep(10)", tts)
        self.assertIn("failed after three bounded attempts", tts)

    def test_audio_validator_diagnostics_are_provider_neutral(self):
        source = (ROOT / "z_image_base_pipeline.py").read_text(encoding="utf-8")
        start = source.index("def validate_audio(")
        end = source.index("def create_gemini_editing_plan(", start)
        validator = source[start:end]
        self.assertIn("Narration audio is missing or empty.", validator)
        self.assertIn("Narration audio has no decodable audio stream.", validator)
        self.assertNotIn("Chatterbox", validator)

    def test_unapproved_draft_is_not_mislabeled_as_approved_script(self):
        worker = (ROOT / "constitution_article1_edge_worker.py").read_text(encoding="utf-8")
        self.assertIn('if final_qa_state.get("approved") is True:', worker)
        self.assertIn('write_json(f"{article_prefix}_script_for_render.json", script)', worker)
        workflow = (ROOT / ".github/workflows/constitution-article1-edge-worker.yml").read_text(encoding="utf-8")
        self.assertIn('root.glob("article*_script_for_render.json")', workflow)
        self.assertIn('root.glob("article*_retained_draft_needs_review.json")', workflow)
        self.assertIn('inputs.publish == true', workflow)

    def test_render_result_keeps_qa_state_and_warning_count(self):
        source = (ROOT / "constitution_article1_edge_worker.py").read_text(encoding="utf-8")
        self.assertIn('"qa_approved": final_qa.get("approved") is True', source)
        self.assertIn('"qa_verdict": final_qa.get("verdict", "not_available")', source)
        self.assertIn('"validation_warning_count": warning_count', source)


if __name__ == "__main__":
    unittest.main()

class ConstitutionWorkerSpeedAndProgressTests(unittest.TestCase):
    def test_edge_tts_rate_is_1_2x(self):
        source = (ROOT / "constitution_article1_edge_worker.py").read_text(encoding="utf-8")
        self.assertIn('rate="+20%"', source)
        self.assertIn('"playback_rate":"1.2x"', source)

    def test_worker_persists_render_completion_for_resume_controller(self):
        source = (ROOT / "constitution_article1_edge_worker.py").read_text(encoding="utf-8")
        self.assertIn("constitution_series.record_rendered_episode(script)", source)
        series = (ROOT / "constitution_series.py").read_text(encoding="utf-8")
        self.assertIn("def record_rendered_episode(script):", series)

    def test_media_filter_does_not_gate_on_license_text_match_or_dimensions(self):
        source = (ROOT / "z_image_base_pipeline.py").read_text(encoding="utf-8")
        start = source.index("def _image_candidate_rejection(")
        end = source.index("\n\ndef _download_media", start)
        function = source[start:end]
        self.assertNotIn("license", function.lower())
        self.assertNotIn("no_textual_topic_match", function)
        self.assertNotIn("image_dimensions_below_content_threshold", function)
        self.assertIn("decorative_or_advertising_asset", function)


class Article1ResumeAndMediaPolicyTests(unittest.TestCase):
    def test_newer_rendered_part_wins_over_older_facebook_publication(self):
        source = (ROOT / "series_publication.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        node = next(n for n in tree.body if isinstance(n, ast.FunctionDef)
                    and n.name == "choose_next_action")
        namespace = {"RuntimeError": RuntimeError}
        exec(compile(ast.Module(body=[node], type_ignores=[]),
                     "<choose-next-action>", "exec"), namespace)
        choose = namespace["choose_next_action"]
        registry = {"sequence": [
            {"id": "1", "status": "active"},
            {"id": "2", "status": "active"},
            {"id": "3", "status": "active"},
        ]}
        progress = {
            "current_article": "1",
            "article_status": "in_progress",
            "episodes": [{"article": "1", "status": "retained_with_warnings"}],
            "rendered_episodes": [{
                "article": "1", "episode_id": "article-1-part-2",
                "part_number": 2, "article_complete": False,
                "rendered_at": "2026-12-28T12:00:00+00:00"
            }]
        }
        older_publication = {
            "article_number": "1", "episode_id": "article-1-part-1",
            "article_complete": False, "published_at": "2026-12-28T10:00:00+00:00"
        }
        result = choose(older_publication, progress, registry)
        self.assertEqual(result["action"], "continue_article")
        self.assertEqual(result["article"], "1")
        self.assertEqual(result["based_on"]["episode_id"], "article-1-part-2")

    def test_newer_rendered_complete_article_advances_even_without_new_facebook_post(self):
        source = (ROOT / "series_publication.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        node = next(n for n in tree.body if isinstance(n, ast.FunctionDef)
                    and n.name == "choose_next_action")
        namespace = {"RuntimeError": RuntimeError}
        exec(compile(ast.Module(body=[node], type_ignores=[]),
                     "<choose-next-action>", "exec"), namespace)
        registry = {"sequence": [
            {"id": "1", "status": "active"},
            {"id": "2", "status": "active"},
            {"id": "3", "status": "active"},
        ]}
        progress = {
            "current_article": "1",
            "rendered_episodes": [{
                "article": "1", "episode_id": "article-1-part-3",
                "part_number": 3, "article_complete": True,
                "rendered_at": "2026-12-28T12:00:00+00:00"
            }]
        }
        older_publication = {"article_number": "1", "episode_id": "article-1-part-1",
                             "article_complete": False, "published_at": "2026-12-28T10:00:00+00:00"}
        result = namespace["choose_next_action"](older_publication, progress, registry)
        self.assertEqual(result["action"], "next_article")
        self.assertEqual(result["article"], "2")

    def test_media_candidate_discovery_does_not_gate_on_branding_or_license_metadata(self):
        source = (ROOT / "z_image_base_pipeline.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        node = next(n for n in tree.body if isinstance(n, ast.FunctionDef)
                    and n.name == "_image_candidate_rejection")
        namespace = {}
        exec(compile(ast.Module(body=[node], type_ignores=[]),
                     "<media-candidate-policy>", "exec"), namespace)
        reject = namespace["_image_candidate_rejection"]
        self.assertEqual(reject("https://example.org/logo-photo.jpg", "logo", "advertisement"),
                         "decorative_or_advertising_asset")
        self.assertIsNone(reject("https://example.org/archive.jpg", "historical photograph", "unknown license"))
        self.assertIsNone(reject("https://example.org/archive.jpg", "historical photograph", "all rights reserved"))
        self.assertIn('"license": x.get("license", "")', source)
        self.assertIn('item.get("private") == "true"', source)

    def test_edge_voice_synthesis_is_explicitly_1_2x(self):
        source = (ROOT / "constitution_article1_edge_worker.py").read_text(encoding="utf-8")
        self.assertIn('rate="+20%"', source)
        self.assertIn('"playback_rate":"1.2x"', source)
