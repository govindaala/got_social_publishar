import ast
import json
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]

class ConstitutionSeriesContractTests(unittest.TestCase):
    def test_constitution_module_compiles(self):
        source = (ROOT / "constitution_series.py").read_text(encoding="utf-8")
        ast.parse(source)
        self.assertIn("build_article_episode", source)
        self.assertIn("followup_exa_queries", source)
        self.assertIn("CONSTITUTION_ARTICLE_QA_CLAIM_BATCH", source)

    def test_processor_uses_selected_article_without_article_one_guard(self):
        source = (ROOT / "constitution_series.py").read_text(encoding="utf-8")
        self.assertIn("_select_provision_from_publication_ledger", source)
        self.assertIn("publication.choose_next_action", source)
        self.assertNotIn('if article != "1":', source)
        self.assertNotIn("Article 1 only", source)
        self.assertIn('state["article_status"] = "complete"', source)
        self.assertIn("article_coverage_by_provision", source)
        self.assertIn("constitution_article_{article}_research", source)


    def test_universal_research_protocol_and_registry_contract_exist(self):
        import json
        protocol = (ROOT / "docs/CONSTITUTION_RESEARCH_TEACHING_PROTOCOL.md").read_text(encoding="utf-8")
        registry = json.loads((ROOT / "data/constitution_provision_registry.json").read_text(encoding="utf-8"))
        self.assertIn("Search for contrary authority", protocol)
        self.assertIn("no fixed episode count", protocol)
        self.assertTrue(registry["sequence_policy"]["never_calculate_next_provision_by_integer_increment"])
        self.assertEqual(registry["registry_status"], "not_populated")
        builder = (ROOT / "scripts/build_constitution_registry.py").read_text(encoding="utf-8")
        self.assertIn("legislative.gov.in", builder)
        self.assertIn("parse_contents", builder)
        self.assertIn("21A", builder)

    def test_exa_followups_are_required_for_research_gaps(self):
        source = (ROOT / "constitution_series.py").read_text(encoding="utf-8")
        self.assertIn("first_cycle = max(1, int(research.get(\"cycle\", 1)))", source)
        self.assertIn("for review_attempt in range(4):", source)
        self.assertIn("cycle = first_cycle + review_attempt", source)
        self.assertIn("if not queries:", source)
        self.assertIn("no genuinely new follow-up", source)
        self.assertIn("legal evidence gap remains blocked", source)

    def test_bill_explanatory_date_is_not_confused_with_act_commencement(self):
        from constitution_series import _is_bill_date_vs_act_commencement_false_positive
        self.assertTrue(_is_bill_date_vs_act_commencement_false_positive(
            "Statement of Objects and Reasons referenced October 1, 1956, "
            "whereas Section 1(2) of the Act specifies November 1, 1956 as commencement."
        ))
        self.assertFalse(_is_bill_date_vs_act_commencement_false_positive(
            "The enacted Act's commencement date is disputed: October 1, 1956 versus November 1, 1956."
        ))
        self.assertFalse(_is_bill_date_vs_act_commencement_false_positive(
            "The Seventh Amendment Act came into force on November 1, 1956."
        ))

    def test_research_query_deduplication_blocks_exact_and_near_duplicates(self):
        from constitution_series import _filter_unseen_queries

        attempted = [
            "Constituent Assembly Debates official transcript Volume VII 17 November 1948 pages 432-437",
        ]
        candidates = [
            "constituent assembly debates official transcript volume vii 17 november 1948 pages 432 437",
            "Official Gazette Constitution Thirty-Fifth Amendment Act 1974 India",
        ]
        self.assertEqual(
            _filter_unseen_queries(candidates, attempted),
            ["Official Gazette Constitution Thirty-Fifth Amendment Act 1974 India"],
        )

    def test_research_source_registry_only_accepts_new_source_urls(self):
        from constitution_series import _new_source_results

        existing = [{"url": "https://example.gov.in/record/1", "title": "Old"}]
        incoming = [
            {"url": "https://example.gov.in/record/1/", "title": "Duplicate"},
            {"url": "https://example.gov.in/record/2", "title": "New"},
            {"title": "No canonical URL"},
        ]
        self.assertEqual(
            _new_source_results(existing, incoming),
            [{"url": "https://example.gov.in/record/2", "title": "New"}],
        )

    def test_research_prompt_tracks_queries_and_new_source_yield(self):
        source = (ROOT / "constitution_series.py").read_text(encoding="utf-8")
        for marker in (
            "ANTI-REPETITION RULES", "KNOWN SOURCE URLS", "OPEN WEB DISCOVERY",
            "recommended_websites", "LiveLaw", "browser-extracted text", "query_log",
            "new_source_count", "zero new source URLs", "_filter_unseen_queries",
            "_new_source_results", "extract_source_texts",
        ):
            self.assertIn(marker, source)

    def test_two_of_five_approved_evidence_passages_are_sufficient(self):
        from constitution_series import _evidence_findings_approved

        findings = [
            {"index": 0, "approved": True, "status": "VERIFIED"},
            {"index": 1, "approved": False, "status": "REJECTED"},
            {"index": 2, "approved": True, "status": "VERIFIED"},
            {"index": 3, "approved": False, "status": "REJECTED"},
            {"index": 4, "approved": False, "status": "REJECTED"},
        ]
        self.assertTrue(_evidence_findings_approved(findings, 5))
        self.assertFalse(_evidence_findings_approved(findings[:1], 5))

    def test_noncritical_evidence_gaps_remain_open_without_blocking(self):
        from constitution_series import _evidence_findings_approved
        findings = [
            {"index": 0, "approved": False, "status": "NEEDS_REVIEW", "notes": "PDF extraction partial"},
            {"index": 1, "approved": True, "status": "VERIFIED"},
            {"index": 2, "approved": False, "status": "NEEDS_REVIEW", "notes": "Locator needs follow-up"},
        ]
        self.assertTrue(_evidence_findings_approved(findings, 3))
        self.assertFalse(_evidence_findings_approved([
            {"index": 0, "approved": False, "status": "REJECTED"},
        ], 1))

    def test_quote_matching_normalizes_whitespace_only(self):
        from constitution_series import _normalized_quote_text
        quote = "Article 2\nThe Parliament may by law admit"
        source = "Article 2   The Parliament may\nby law admit"
        self.assertIn(_normalized_quote_text(quote), _normalized_quote_text(source))
        self.assertNotIn(_normalized_quote_text("The Parliament shall by law admit"),
                         _normalized_quote_text(source))

    def test_quote_normalization_handles_unicode_and_pdf_line_wrap_artifacts(self):
        from constitution_series import _normalized_quote_text, _quote_matches_source
        quote = "The Parliament may by law admit into the Union, or establish, new States"
        source = "The Parliament may by law admit into the Union, or establish, new\u00a0States"
        self.assertTrue(_quote_matches_source({"text": source}, quote))
        wrapped = "The Parliament may by law admit into the Union, or establish, new\nStates"
        self.assertEqual(_normalized_quote_text(wrapped), _normalized_quote_text(quote))

    def test_quote_diagnostics_identify_source_field_and_failure(self):
        from constitution_series import _quote_match_diagnostics
        quote = "The Parliament may by law admit into the Union, or establish, new States"
        result = _quote_match_diagnostics({"browser_text": "partial", "text": quote}, quote)
        self.assertTrue(result["matched"])
        self.assertEqual(result["matched_field"], "text")
        failed = _quote_match_diagnostics({"text": "unrelated source text"}, quote)
        self.assertFalse(failed["matched"])
        self.assertEqual(failed["reason"], "not_found_in_retrieved_text")

    def test_quote_verification_accepts_exact_match_in_either_source_version(self):
        from constitution_series import _quote_matches_source
        quote = "The Parliament may by law admit into the Union, or establish, new States"
        record = {
            "browser_text": "A short, incomplete browser extraction with no quoted passage.",
            "text": "Constitution text: " + quote + ". Additional source material.",
        }
        self.assertTrue(_quote_matches_source(record, quote))
        record["text"] = "Constitution text: The Parliament shall by law admit into the Union, or establish, new States."
        self.assertFalse(_quote_matches_source(record, quote))

    def test_quote_verification_does_not_accept_short_or_reworded_quotes(self):
        from constitution_series import _quote_matches_source
        source = "The Parliament may by law admit into the Union, or establish, new States"
        self.assertFalse(_quote_matches_source({"text": source}, "The Parliament may by law"))
        self.assertFalse(_quote_matches_source({"text": source},
                         "The Parliament shall by law admit into the Union, or establish, new States"))

    def test_gemini_website_suggestions_become_domain_scoped_searches(self):
        from constitution_series import _website_followup_queries
        result = _website_followup_queries([{
            "domain": "livelaw.in", "rationale": "case report",
            "gap": "Article 2 debate", "suggested_query": "Constituent Assembly debate Article 2",
        }, {"domain": "https://bad.example/path", "suggested_query": "ignore"}])
        self.assertEqual(result, ["site:livelaw.in Constituent Assembly debate Article 2 Article 2 debate"])

    def test_narration_has_no_fixed_word_count_limit(self):
        source = (ROOT / "constitution_series.py").read_text(encoding="utf-8")
        self.assertNotIn("len(str(draft[\"narration\"]).split()) < 200", source)
        self.assertNotIn("shorter than 200 words", source)
        self.assertIn("There is NO fixed word limit", source)

    def test_no_unverified_source_urls_can_enter_script(self):
        source = (ROOT / "constitution_series.py").read_text(encoding="utf-8")
        self.assertIn('valid_urls = {x.get("url") for x in research.get("results", []) if isinstance(x, dict)}', source)
        self.assertIn('draft["source_urls"] = original_urls', source)
        self.assertIn('source_not_in_research_index', source)
        self.assertNotIn('draft["source_urls"] = [u for u in draft.get("source_urls", []) if u in valid_urls]', source)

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

    def test_each_episode_requires_claim_linked_source_evidence_passages(self):
        source = (ROOT / "constitution_series.py").read_text(encoding="utf-8")
        config = (ROOT / "data/constitution_series_config.json").read_text(encoding="utf-8")
        for marker in ("evidence_passages", "exact_quote", "locator_type", "screenshot_instruction",
                       "evidence_passage_findings", "_save_review_record", "writer_response", "qa_note"):
            self.assertIn(marker, source)
        self.assertIn('"source_evidence_screenshots"', config)
        self.assertIn('"highlight_exact_supporting_words_on_a_copy_only": true', config)
        self.assertIn("exact contiguous verbatim excerpt is actually available", source)
        self.assertIn("do not add ellipses", source)
        self.assertIn("stitch together separate passages", source)
        self.assertIn('"block_render_when_source_quote_or_locator_cannot_be_verified": false', config)


    def test_evidence_qa_gate_accepts_verified_status_and_legacy_approved_boolean(self):
        from constitution_series import _evidence_findings_approved

        self.assertTrue(_evidence_findings_approved([
            {"status": "VERIFIED", "finding": "Verified exact match with primary source."},
            {"approved": True},
        ], 2))
        self.assertTrue(_evidence_findings_approved([
            {"approved": True},
        ], 1))
        self.assertFalse(_evidence_findings_approved([
            {"status": "REJECTED", "approved": False},
        ], 1))
        self.assertFalse(_evidence_findings_approved([
            {"status": "VERIFIED"},
        ], 2))
        self.assertFalse(_evidence_findings_approved([], 1))

    def test_qa_uses_separate_versioned_memos_and_bounded_correction_loop(self):
        source = (ROOT / "constitution_series.py").read_text(encoding="utf-8")
        for marker in (
            "def _content_hash", "def _save_review_record", "content_sha256",
            "writer_response", "qa_note", "max_correction_rounds = 3",
            "CONSTITUTION_ARTICLE_WRITER_CORRECTION",
            "Writer returned unchanged content", "base.save_checkpoint(f\"constitution_article_{article}_episode\", None)",
        ):
            self.assertIn(marker, source)
        self.assertIn("corrected_episode", source)
        self.assertIn("previous_content_sha256", source)
        self.assertIn("returned_content_sha256", source)

    def test_render_dimensions_are_landscape_3_2(self):
        source = (ROOT / "z_image_base_pipeline.py").read_text(encoding="utf-8")
        self.assertIn('(video.get("width"),video.get("height"))!=(1620,1080)', source)
        self.assertNotIn('!=(1080,1920)', source)


    def test_manual_publication_confirmation_bypass_is_explicit_and_does_not_fake_publication(self):
        source = (ROOT / "constitution_series.py").read_text(encoding="utf-8")
        workflow = (ROOT / ".github/workflows/space-reels-parallel-production.yml").read_text(encoding="utf-8")
        self.assertIn('CONSTITUTION_BYPASS_PUBLICATION_CONFIRMATION', source)
        self.assertIn('state["article_status"] = "in_progress"', source)
        self.assertIn('ledger_unchanged=true', source)
        self.assertIn('bypass_publication_confirmation:', workflow)
        self.assertIn('CONSTITUTION_BYPASS_PUBLICATION_CONFIRMATION: ${{ inputs.bypass_publication_confirmation }}', workflow)
        self.assertIn('default: false', workflow[workflow.index('bypass_publication_confirmation:'):workflow.index('reconcile_article1:')])


    def test_historical_events_are_separated_from_law_and_court_holdings(self):
        source = (ROOT / "constitution_series.py").read_text(encoding="utf-8")
        for marker in (
            "CRITICAL DOMAIN SEPARATION", "historical_event", "court_holding",
            "operative_law", "original Constituent Assembly Debates",
            "two independent reputable historical/news/academic",
            "Do not demand a court judgment for a historical event",
        ):
            self.assertIn(marker, source)

    def test_semantic_claim_review_accepts_paraphrase_but_checks_roles(self):
        source = (ROOT / "constitution_series.py").read_text(encoding="utf-8")
        for marker in (
            "SEMANTIC PARAPHRASE RULE",
            "SEMANTIC VALIDATION IS MANDATORY",
            "never by exact-word, exact-line, phrase-overlap or verbatim-sentence matching",
            "गोडसे ने गांधी की हत्या की",
            "गोडसे ने गांधी का वध किया",
            "गांधी ने गोडसे की हत्या की",
            "actor_match", "target_match", "negation_causation_match",
            "SUPPORTED / NEEDS_REVIEW / UNSUPPORTED",
            "A paraphrase or synonym mismatch alone must NEVER cause rejection",
        ):
            self.assertIn(marker, source)

    def test_semantic_qa_requires_findings_and_rejects_unsupported_claims(self):
        from constitution_series import _semantic_claim_findings_safe

        self.assertFalse(_semantic_claim_findings_safe(None))
        self.assertTrue(_semantic_claim_findings_safe([
            {"claim_text": "वध किया", "status": "SUPPORTED"},
            {"claim_text": "एक अस्पष्ट विवरण", "status": "NEEDS_REVIEW"},
        ]))
        self.assertFalse(_semantic_claim_findings_safe([
            {"claim_text": "कर्ता उलट गया", "status": "UNSUPPORTED"},
        ]))
        self.assertFalse(_semantic_claim_findings_safe([
            {"claim_text": "स्थिति", "status": "MAYBE"},
        ]))

    def test_exact_source_excerpt_is_separate_from_narration_wording(self):
        source = (ROOT / "constitution_series.py").read_text(encoding="utf-8")
        self.assertIn("source evidence quote is a separate verbatim excerpt", source)
        self.assertIn("does NOT have to repeat the narration wording", source)
        self.assertIn("do not change wording merely to imitate a source phrase", source)

    def test_unmatched_quote_is_sent_to_independent_qa_before_hard_gate(self):
        from constitution_series import _validate_episode_draft
        draft = {
            "topic": "Historical fact", "title": "Test", "narration": "A historical event happened.",
            "caption": "Test", "learning_objective": "Understand the event",
            "source_urls": ["https://example.org/history"],
            "evidence_passages": [{
                "claim_type": "historical_event", "claim_text": "A historical event happened.",
                "source_url": "https://example.org/history", "source_title": "Archive",
                "exact_quote": "This sentence is not present in the extracted source text, but is long enough.",
                "locator_type": "html_heading_or_paragraph", "locator": "Section 1",
                "screenshot_instruction": "Capture the cited paragraph."
            }]
        }
        research = {"results": [{"url": "https://example.org/history", "text": "Different historical source text."}]}
        self.assertEqual(_validate_episode_draft(draft, research, strict_quotes=False)["topic"], "Historical fact")
        validated = _validate_episode_draft(draft, research, strict_quotes=True)
        self.assertFalse(validated["evidence_passages"][0]["quote_verification"]["matched"])

    def test_evidence_url_may_be_a_deeper_page_on_a_registered_website(self):
        from constitution_series import _validate_episode_draft
        draft = {
            "topic": "Historical fact", "title": "Test", "narration": "A historical event happened.",
            "caption": "Test", "learning_objective": "Understand the event",
            "source_urls": ["https://example.org/"],
            "evidence_passages": [{
                "claim_type": "historical_event", "claim_text": "A historical event happened.",
                "source_url": "https://example.org/archive/constituent-assembly/debate-17-november-1948",
                "source_title": "Constituent Assembly Debates", "exact_quote": "A sufficiently long quotation not in indexed text.",
                "locator_type": "html_heading_or_paragraph", "locator": "Debate proceedings",
                "screenshot_instruction": "Capture the exact passage."
            }]
        }
        research = {"results": [{"url": "https://example.org/", "text": "Homepage only."}]}
        validated = _validate_episode_draft(draft, research, strict_quotes=True)
        self.assertEqual(validated["evidence_passages"][0]["source_url"],
                         "https://example.org/archive/constituent-assembly/debate-17-november-1948")

    def test_missing_verbatim_quote_is_preserved_as_open_gap_not_a_blocker(self):
        from constitution_series import _validate_episode_draft
        draft = {
            "topic": "Constitutional history", "title": "Article 1 context",
            "narration": "संविधान सभा में इस विषय पर चर्चा हुई।",
            "caption": "इतिहास और संदर्भ", "learning_objective": "Understand the debate",
            "source_urls": ["https://example.org/"],
            "evidence_passages": [{
                "claim_type": "historical_event",
                "claim_text": "संविधान सभा में इस विषय पर चर्चा हुई।",
                "source_url": "https://example.org/debate",
                "source_title": "Constituent Assembly debate record",
                "exact_quote": "",
                "locator_type": "html_heading_or_paragraph",
                "locator": "Debate section",
                "screenshot_instruction": "Capture the relevant debate section."
            }]
        }
        research = {"results": [{
            "url": "https://example.org/",
            "text": "Homepage only.",
            "browser_status": "html_empty"
        }]}
        validated = _validate_episode_draft(draft, research, strict_quotes=False)
        passage = validated["evidence_passages"][0]
        self.assertEqual(passage["exact_quote"], "")
        self.assertEqual(passage["quote_verification"]["status"], "NEEDS_REVIEW")
        self.assertEqual(validated["evidence_gaps"][0]["type"], "quote_extraction_unavailable")
        self.assertEqual(passage["claim_text"], "संविधान सभा में इस विषय पर चर्चा हुई।")

    def test_unmatched_evidence_metadata_is_warning_only_and_preserved(self):
        import os
        from pathlib import Path
        from constitution_series import _validate_episode_draft
        log_path = Path("space_reels_output/constitution_validation_warnings.jsonl")
        if log_path.exists():
            log_path.unlink()
        draft = {
            "topic": "History", "title": "Debate", "narration": "The debate mattered.",
            "caption": "Context", "learning_objective": "Understand context",
            "source_urls": ["https://unknown.example/source"],
            "evidence_passages": [{
                "claim_text": "The debate mattered.",
                "source_url": "https://unknown.example/source",
                "source_title": "Unindexed source",
                "exact_quote": "",
                "locator_type": "unknown_format",
                "locator": "Somewhere in the source",
                "screenshot_instruction": "Capture the source"
            }]
        }
        validated = _validate_episode_draft(draft, {"results": []})
        self.assertEqual(validated["source_urls"], ["https://unknown.example/source"])
        self.assertEqual(validated["evidence_passages"][0]["claim_text"], "The debate mattered.")
        self.assertEqual(validated["evidence_passages"][0]["locator_type"], "unknown_format")
        self.assertTrue(log_path.exists())
        log = log_path.read_text(encoding="utf-8")
        self.assertIn("source_not_in_research_index", log)
        self.assertIn("locator_not_recognized", log)
        self.assertNotIn("CONSTITUTION_VALIDATION_WARNING", validated["narration"])

    def test_evidence_url_on_an_unregistered_website_is_warning_only_and_preserved(self):
        from constitution_series import _validate_episode_draft
        draft = {
            "topic": "Historical fact", "title": "Test", "narration": "A historical event happened.",
            "caption": "Test", "learning_objective": "Understand the event",
            "source_urls": ["https://example.org/"],
            "evidence_passages": [{
                "claim_type": "historical_event", "claim_text": "A historical event happened.",
                "source_url": "https://unrelated.example.net/archive", "source_title": "Other site",
                "exact_quote": "A sufficiently long quotation from a completely different site.",
                "locator_type": "html_heading_or_paragraph", "locator": "Section",
                "screenshot_instruction": "Capture the exact passage."
            }]
        }
        research = {"results": [{"url": "https://example.org/", "text": "Homepage only."}]}
        validated = _validate_episode_draft(draft, research, strict_quotes=True)
        self.assertEqual(validated["evidence_passages"][0]["source_url"], "https://unrelated.example.net/archive")
        self.assertEqual(validated["evidence_passages"][0]["claim_text"], "A historical event happened.")



    def test_episode_draft_may_have_no_screenshot_passages_when_sources_are_researched(self):
        from constitution_series import _validate_episode_draft
        draft = {
            "topic": "Historical context", "title": "Test episode",
            "narration": "A coherent explanation.", "caption": "Test",
            "learning_objective": "Understand the subject",
            "source_urls": ["https://example.org/"], "evidence_passages": []
        }
        research = {"results": [{"url": "https://example.org/", "text": "Retrieved and checked source text."}]}
        self.assertEqual(_validate_episode_draft(draft, research)["evidence_passages"], [])
        draft.pop("evidence_passages")
        self.assertEqual(_validate_episode_draft(draft, research)["evidence_passages"], [])


    def test_page_preflight_and_publish_retries_are_idempotent(self):
        workflow = (ROOT / ".github/workflows/space-reels-parallel-production.yml").read_text(encoding="utf-8")
        self.assertIn("Validate selected Facebook Page before research and any Kaggle GPU request", workflow)
        self.assertIn("FACEBOOK_EXISTING_PUBLICATION_REUSED", workflow)
        self.assertIn("INSTAGRAM_EXISTING_PUBLICATION_REUSED", workflow)
        self.assertIn("INSTAGRAM_SKIPPED_PAGE_NOT_LINKED", workflow)
        self.assertIn("FB_PAGE_ID: ${{ inputs.facebook_page_id }}", workflow)

    def test_writer_prompt_supports_storytelling_and_unlimited_parts(self):
        source = (ROOT / "constitution_series.py").read_text(encoding="utf-8")
        self.assertIn("thoughtful, engaging Hindi teacher", source)
        self.assertIn("never force the whole Article into one video", source)
        self.assertIn("There is no maximum Part count", source)
        self.assertIn("screenshots are illustrative supporting visuals", source)


    def test_jina_reader_is_primary_html_reader_with_safe_fallbacks(self):
        source = (ROOT / "research_sources.py").read_text(encoding="utf-8")
        for marker in (
            "https://r.jina.ai/", "X-Return-Format", "jina_markdown_extracted",
            "playwright_fallback", "_public_http_url(url)", "JINA_MIN_INTERVAL_SECONDS",
        ):
            self.assertIn(marker, source)
        self.assertIn("pdf_extracted", source)
        self.assertIn("browser_page_count", source)
        self.assertIn("return text", source)
        self.assertNotIn("return text[:MAX_TEXT]", source)
        self.assertNotIn('re.sub(r"\\x00", "", text)[:MAX_TEXT]', source)

    def test_chatterbox_chunker_merges_short_sentences_without_splitting(self):
        notebook = json.loads((ROOT / "notebooks/chatterbox_hindi_voice_only.ipynb").read_text(encoding="utf-8"))
        code = "".join(next(cell.get("source", []) for cell in notebook["cells"] if cell.get("cell_type") == "code" and "split_text_for_chatterbox" in "".join(cell.get("source", []))))
        tree = ast.parse(code)
        function = next(node for node in tree.body
                        if isinstance(node, ast.FunctionDef) and node.name == "split_text_for_chatterbox")
        namespace = {"re": __import__("re")}
        exec(compile(ast.Module(body=[function], type_ignores=[]), "<chatterbox-splitter>", "exec"), namespace)
        split = namespace["split_text_for_chatterbox"]
        text = "हाँ। यह एक छोटा वाक्य है। अब संविधान की प्रस्तावना के ऐतिहासिक संदर्भ को विस्तार से समझते हैं।"
        chunks = split(text)
        self.assertEqual(" ".join(chunks), text)
        self.assertEqual(len(chunks), 1)
        long_sentence = "यह " + ("बहुत महत्वपूर्ण शब्द " * 45) + "है।"
        self.assertEqual(split(long_sentence), [long_sentence])
        self.assertIn("chunks=split_text_for_chatterbox(tts_text)", code)
        self.assertNotIn("max_chars=120", code)
        self.assertNotIn("candidate) > max_chars", code)

if __name__ == "__main__":
    unittest.main()
