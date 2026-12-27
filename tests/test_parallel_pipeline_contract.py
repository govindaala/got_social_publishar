"""Static contract checks for the independent FLUX and Chatterbox production jobs."""
import ast
import json
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github/workflows/space-reels-parallel-production.yml"


def notebook_code(path):
    data = json.loads((ROOT / path).read_text(encoding="utf-8"))
    cells = [c for c in data.get("cells", []) if c.get("cell_type") == "code"]
    if not cells:
        raise AssertionError(f"{path}: no code cells")
    sources = []
    for index, cell in enumerate(cells, 1):
        source = "".join(cell.get("source", []))
        ast.parse(source, filename=f"{path}:cell-{index}")
        sources.append(source)
    return "\n".join(sources)


class ParallelPipelineContractTests(unittest.TestCase):
    def test_flux_notebook_is_independent_and_emits_manifest(self):
        code = notebook_code("notebooks/flux2_klein_image_only.ipynb")
        self.assertIn("Flux2KleinPipeline", code)
        self.assertIn("z_image_manifest.json", code)
        self.assertNotIn("ChatterboxTTS", code)
        self.assertNotIn("narration.wav", code)

    def test_flux_notebook_has_per_image_retries_validation_and_checkpoints(self):
        code = notebook_code("notebooks/flux2_klein_image_only.ipynb")
        for required in (
            "IMAGE_MAX_ATTEMPTS=3",
            "RETRY_WAIT_SECONDS=10",
            "time.sleep(RETRY_WAIT_SECONDS)",
            "check.size==(IMAGE_WIDTH,IMAGE_HEIGHT)",
            "check.format=='PNG'",
            "checkpoint_tmp.replace(manifest_path)",
            "FLUX2_KLEIN_RESUME_SKIP",
            "prompt_sha256",
        ):
            self.assertIn(required, code)
        self.assertIn("production_input.json was not found", code)
        self.assertIn("non-empty jobs list", code)

    def test_chatterbox_notebook_is_independent_and_emits_all_voice_outputs(self):
        code = notebook_code("notebooks/chatterbox_hindi_voice_only.ipynb")
        self.assertIn("ChatterboxTTS", code)
        self.assertIn("script.json", code)
        self.assertIn("voice_reference.wav", code)
        for output in ("narration.wav", "narration.srt", "audio_manifest.json"):
            self.assertIn(output, code)
        self.assertNotIn("Flux2KleinPipeline", code)


    def test_chatterbox_number_normalizer_speaks_dates_years_ordinals_ranges_and_labels(self):
        data = json.loads((ROOT / "notebooks/chatterbox_hindi_voice_only.ipynb").read_text(encoding="utf-8"))
        source = "".join(next(c for c in data["cells"] if c.get("cell_type") == "code")["source"])
        tree = ast.parse(source)
        names = {"hindi_number_to_words", "hindi_year_to_words", "normalize_hindi_tts_numbers"}
        nodes = [
            node for node in tree.body
            if (isinstance(node, ast.FunctionDef) and node.name in names)
            or (
                isinstance(node, ast.Assign)
                and any(isinstance(target, ast.Name) and target.id == "_HINDI_SMALL_NUMBERS"
                        for target in node.targets)
            )
        ]
        namespace = {"re": __import__("re")}
        exec(compile(ast.Module(body=nodes, type_ignores=[]), "hindi_tts_normalizer", "exec"), namespace)
        normalize = namespace["normalize_hindi_tts_numbers"]
        self.assertEqual(normalize("17 नवंबर 1949"), "सत्रह नवंबर उन्नीस सौ उनचास")
        self.assertEqual(normalize("1993"), "उन्नीस सौ तिरानवे")
        self.assertEqual(normalize("35वाँ संशोधन"), "पैंतीसवाँ संशोधन")
        self.assertEqual(normalize("अनुच्छेद 2A"), "अनुच्छेद दो ए")
        self.assertEqual(normalize("धारा 1–5"), "धारा एक से पाँच")
        self.assertEqual(normalize("17/11/1949"), "सत्रह नवंबर उन्नीस सौ उनचास")
        self.assertEqual(normalize("वर्ष २०२६"), "वर्ष दो हज़ार छब्बीस")

    def test_chatterbox_uses_normalized_tts_copy_without_mutating_article_text(self):
        code = notebook_code("notebooks/chatterbox_hindi_voice_only.ipynb")
        self.assertIn("tts_text=normalize_hindi_tts_numbers(text)", code)
        self.assertIn("chunks=split_text_for_chatterbox(tts_text)", code)
        self.assertIn("def split_text_for_chatterbox(value, soft_target_chars=240, min_chunk_words=7)", code)
        self.assertIn("sentence_boundary_only", code)
        self.assertIn("short_sentence_merging", code)
        self.assertNotIn("max_chars=120", code)
        self.assertNotIn("candidate) > max_chars", code)
        self.assertIn("expected_norm=normalize_for_speech_match(tts_text)", code)
        self.assertIn("'source_script_unchanged':True", code)

    def test_workflow_runs_both_gpu_jobs_in_parallel_after_prepare(self):
        workflow = WORKFLOW.read_text(encoding="utf-8")
        self.assertIn("  image-generation:\n    needs: [prepare, submit-kaggle]", workflow)
        self.assertIn("  voice-generation:\n    needs: [prepare, submit-kaggle]", workflow)
        self.assertRegex(workflow, r"render:\n\s+needs: \[prepare, image-generation, voice-generation\]")
        self.assertIn("notebooks/flux2_klein_image_only.ipynb", workflow)
        self.assertIn("notebooks/chatterbox_hindi_voice_only.ipynb", workflow)
        self.assertIn("got-constitution-images-", workflow)
        self.assertIn("got-constitution-voice-", workflow)

    def test_storyboard_is_preserved_for_shot_level_renderer(self):
        workflow = WORKFLOW.read_text(encoding="utf-8")
        self.assertIn("script['visual_plan']=package['visual_plan']", workflow)
        self.assertIn("p.render(script,assets,wav,editing_plan=editing_plan)", workflow)

    def test_preflight_joins_notebook_cells_with_real_newlines(self):
        workflow = WORKFLOW.read_text(encoding="utf-8")
        self.assertIn(r"code='\n'.join", workflow)
        self.assertNotIn(r"code='\\n'.join", workflow)


    def test_render_does_not_copy_mp4_onto_itself(self):
        workflow = WORKFLOW.read_text(encoding="utf-8")
        self.assertIn("video=p.render(script,assets,wav,editing_plan=editing_plan)", workflow)
        self.assertIn("PARALLEL_RENDER_COMPLETE", workflow)
        self.assertNotIn("shutil.copy2(video,p.OUT/'final_space_reel.mp4')", workflow)


    def test_renderer_never_burns_text_or_subtitles_into_video(self):
        source = (ROOT / "z_image_base_pipeline.py").read_text(encoding="utf-8")
        render_source = source[source.index("def render("):source.index("\ndef main():", source.index("def render("))]
        self.assertNotIn("subtitles=filename=", render_source)
        self.assertNotIn("narration.srt", render_source)
        self.assertNotIn("drawtext=", render_source)
        self.assertIn("VIDEO_TEXT_OVERLAYS_DISABLED", render_source)

    def test_constitution_pipeline_uses_multi_source_media_search_before_visual_fallback(self):
        workflow = WORKFLOW.read_text(encoding="utf-8")
        self.assertIn("p.collect_media_for_scenes(script,research)", workflow)
        self.assertNotIn("EXTERNAL_MEDIA_SEARCH_SKIPPED:", workflow)
        self.assertIn("source_media.json", workflow)
        self.assertIn("flux_production_input.json", workflow)
        self.assertIn("source_media.json", workflow)
        self.assertIn("needs.prepare.outputs.flux_needed == 'true'", workflow)
        self.assertIn("source_evidence.json", workflow)
        self.assertIn("validate_evidence_asset_subset", workflow)

    def test_image_filter_rejects_logos_ads_unlabelled_and_off_topic_previews(self):
        source = (ROOT / "z_image_base_pipeline.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        wanted = [node for node in tree.body if isinstance(node, ast.FunctionDef)
                  and node.name in {"_terms", "_image_candidate_rejection"}]
        namespace = {"re": __import__("re")}
        exec(compile(ast.Module(body=wanted, type_ignores=[]), "image_filter_functions", "exec"), namespace)
        reject = namespace["_image_candidate_rejection"]
        self.assertEqual(reject("https://site.test/assets/logo-main.png", "", "", "constitution"),
                         "decorative_or_advertising_asset")
        self.assertEqual(reject("https://ads.example/banner.jpg", "Advertisement", "", "constitution"),
                         "decorative_or_advertising_asset")
        self.assertEqual(reject("https://cdn.example/img/123.jpg", "", "", "constitution article"),
                         "missing_descriptive_image_label")
        self.assertEqual(reject("https://cdn.example/img/123.jpg", "football match", "", "constitution article"),
                         "no_textual_topic_match")
        self.assertIsNone(reject("https://cdn.example/img/parliament.jpg", "Indian parliament building", "", "Indian parliament", 1200, 800))

    def test_exa_source_search_has_no_fixed_domain_allowlist(self):
        source = (ROOT / "z_image_base_pipeline.py").read_text(encoding="utf-8")
        exa = source[source.index("def _exa_source_images"):source.index("\ndef collect_media_for_scenes")]
        self.assertIn("unrestricted public sources", exa.lower())
        self.assertNotIn('"includeDomains":', exa)
        self.assertNotIn("political_media_sources.json", exa)

    def test_browser_image_search_is_not_used_as_production_media_fallback(self):
        source = (ROOT / "z_image_base_pipeline.py").read_text(encoding="utf-8")
        start = source.index("def collect_media(")
        end = source.index("\ndef collect_media_for_scenes(", start)
        media = source[start:end]
        self.assertNotIn("_browser_image_search_screenshots(", media)
        self.assertIn("Browser image-search screenshots are deliberately disabled", media)

    def test_media_renderer_can_choose_relevant_public_video_and_keep_article_collage(self):
        source = (ROOT / "z_image_base_pipeline.py").read_text(encoding="utf-8")
        self.assertIn("desired_image_count=4,desired_video_count=2", source)
        self.assertIn("PER_SCENE_MEDIA_SEARCH_DONE", source)
        self.assertIn("SOURCE_MEDIA_FALLBACK_USED", source)
        self.assertIn("is_article_screenshot_collage", source)

    def test_social_video_download_falls_back_to_real_browser_playback_recording_and_frame_screenshot(self):
        source = (ROOT / "z_image_base_pipeline.py").read_text(encoding="utf-8")
        self.assertIn("def _capture_social_video_playback(", source)
        self.assertIn("record_video_dir=str(temp_dir)", source)
        self.assertIn("SOCIAL_VIDEO_SCREEN_RECORDING_SAVED", source)
        self.assertIn("SOCIAL_VIDEO_FRAME_SCREENSHOT_SAVED", source)
        self.assertIn("_capture_social_video_playback(", source)
        self.assertIn("captured_from_playback", source)
        self.assertIn("video.play()", source)

    def test_public_social_media_sources_are_searched_and_downloaded_when_accessible(self):
        source = (ROOT / "z_image_base_pipeline.py").read_text(encoding="utf-8")
        self.assertIn("Facebook Instagram X YouTube public posts", source)
        self.assertIn("def _social_platform_results(", source)
        self.assertIn("def _download_social_video(", source)
        self.assertIn("yt_dlp.YoutubeDL", source)
        self.assertIn("SOCIAL_PLATFORM_SEARCH_FAILED_CONTINUING", source)
        self.assertIn("login/DRM bypass", source)

    def test_constitution_media_search_is_bounded_per_scene_and_never_uses_browser_preview_fallback(self):
        source = (ROOT / "z_image_base_pipeline.py").read_text(encoding="utf-8")
        start = source.index("def collect_media_for_scenes(")
        collector = source[start:source.index("\ndef capture_article_screenshot_collage(", start)]
        start = source.index("def collect_media(")
        media = source[start:source.index("\ndef collect_media_for_scenes(", start)]
        self.assertIn("[:3]", collector)
        self.assertIn("MEDIA_SCENE_SEARCH_FAILED_CONTINUING", collector)
        self.assertIn("media_search_diagnostics.json", collector)
        self.assertNotIn("_browser_image_search_screenshots(", media)
        self.assertIn("SOURCE_MEDIA_FALLBACK_USED", source)
        self.assertIn("MEDIA_SEARCH_EXHAUSTED_PROCEDURAL_FALLBACK_USED", source)
        self.assertIn("def _create_procedural_documentary_fallback", source)
        self.assertNotIn("visual_fallbacks", source)

    def test_article_screenshots_are_large_one_page_per_slide_without_added_titles(self):
        source = (ROOT / "z_image_base_pipeline.py").read_text(encoding="utf-8")
        capture = source[source.index("def capture_article_screenshot_collage("):source.index("\ndef _gemini_cookie_list(", source.index("def capture_article_screenshot_collage("))]
        self.assertIn("[:8]", capture)
        self.assertIn("One full-size article screenshot per slide", capture)
        self.assertNotIn("मूल समाचार स्रोत", capture)
        self.assertNotIn("रिपोर्ट और संदर्भ", capture)


    def test_constitution_render_is_portrait_1080x1920_and_facebook_only(self):
        source = (ROOT / "z_image_base_pipeline.py").read_text(encoding="utf-8")
        workflow = WORKFLOW.read_text(encoding="utf-8")
        self.assertIn("1080x1920", source)
        self.assertIn("(1080,1920)", source)
        self.assertIn("FB_PAGE_ID: 594991824177930", workflow)
        self.assertIn("न्यायिक ज्ञान न्यूज", workflow)
        self.assertIn("/video_reels", workflow)
        self.assertNotIn("publish-instagram-sciencewala:", workflow)
        self.assertNotIn("inputs.publish_instagram", workflow)

    def test_article_screenshot_auto_fits_main_content_before_capture(self):
        source = (ROOT / "z_image_base_pipeline.py").read_text(encoding="utf-8")
        capture = source[source.index("def capture_article_screenshot_collage("):source.index("\\ndef _gemini_cookie_list(", source.index("def capture_article_screenshot_collage("))]
        self.assertIn("el.style.zoom=String(scale)", capture)
        self.assertIn('target.screenshot(type="jpeg"', capture)

    def test_renderer_prefers_relevant_real_source_media_and_varies_transitions(self):
        source = (ROOT / "z_image_base_pipeline.py").read_text(encoding="utf-8")
        render_source = source[source.index("def render("):source.index("\ndef main():", source.index("def render("))]
        self.assertIn("SOURCE_MEDIA_PREFERRED_OVER_FLUX", render_source)
        self.assertIn("random.shuffle(transitions)", render_source)
        self.assertIn("FFMPEG_TRANSITION_SELECTED", render_source)

    def test_each_run_builds_gemini_edl_from_audio_timed_transcript_and_asset_inventory(self):
        source = (ROOT / "z_image_base_pipeline.py").read_text(encoding="utf-8")
        planner = source[source.index("def create_gemini_editing_plan("):source.index("\ndef _camera_motion_filter", source.index("def create_gemini_editing_plan("))]
        workflow = WORKFLOW.read_text(encoding="utf-8")
        self.assertIn("random.SystemRandom().getrandbits(64)", planner)
        self.assertIn("TIMESTAMPED_SPEECH_CUES_FROM_CHATTERBOX_SRT", planner)
        self.assertIn("AUDIO_METADATA_AND_MEASURED_LOUDNESS", planner)
        self.assertIn("ASSET_INVENTORY_WITH_DESCRIPTIONS_AND_DIMENSIONS", planner)
        self.assertIn("GEMINI_EDIT_ASSET_COUNTS", planner)
        self.assertIn("Single-speaker Hindi Chatterbox narration", planner)
        self.assertIn("contact_bytes.getvalue()", planner)
        self.assertIn("response_mime_type=\"application/json\"", planner)
        self.assertIn("transition_in", planner)
        self.assertIn("source_start_seconds", planner)
        self.assertIn("render_duration_seconds", planner)
        self.assertIn("create_gemini_editing_plan(script,wav,assets,srt_path=srts[0])", workflow)
        self.assertIn("gemini_editing_plan.json", workflow)
        self.assertIn("editing_plan=editing_plan", workflow)

    def test_ffmpeg_uses_gemini_source_in_points_and_transition_choices(self):
        source = (ROOT / "z_image_base_pipeline.py").read_text(encoding="utf-8")
        render_source = source[source.index("def render("):source.index("\ndef main():", source.index("def render("))]
        self.assertIn('shot.get("source_start_seconds")', render_source)
        self.assertIn('sequence[i][3].get("transition_in")', render_source)
        self.assertIn("FFMPEG_APPLYING_GEMINI_EDITING_PLAN", render_source)
        self.assertIn("GEMINI_EDITING_PLAN_SEQUENCE_LOCKED", render_source)

    def test_source_evidence_pdf_fallback_ranks_claim_aligned_pages_without_exact_wording(self):
        from source_evidence import rank_pdf_page_candidates
        pages = [
            "The Assembly discussed language and cultural identity.",
            "Parliament may form a new State by separating territory from an existing State.",
            "A court considered an unrelated taxation dispute."
        ]
        ranked = rank_pdf_page_candidates(
            pages,
            "संसद मौजूदा राज्य से क्षेत्र अलग करके नया राज्य बना सकती है",
            "Parliament may create a new State by separating territory from a State"
        )
        self.assertTrue(ranked)
        self.assertEqual(ranked[0]["page_index"], 1)
        self.assertGreaterEqual(ranked[0]["quote_coverage"], 0.60)

    def test_source_evidence_pdf_fallback_rejects_topic_only_matches(self):
        from source_evidence import rank_pdf_page_candidates
        ranked = rank_pdf_page_candidates(
            ["This document mentions Parliament and State in a general introduction."],
            "Parliament can alter the boundaries of a State",
            "Parliament may alter the boundaries of a State"
        )
        self.assertEqual(ranked, [])

    def test_writer_must_use_exact_retrieved_urls_for_evidence_passages(self):
        source = (ROOT / "constitution_series.py").read_text(encoding="utf-8")
        self.assertIn("Every evidence_passages[].source_url MUST be copied verbatim", source)
        self.assertIn("Every URL used by an evidence passage MUST also appear in source_urls", source)
        self.assertIn("do not cite it: request a targeted research follow-up", source)

    def test_canonical_workflow_is_the_only_full_production_dispatch_path(self):
        workflow = WORKFLOW.read_text(encoding="utf-8")
        self.assertIn("workflow_dispatch:", workflow)
        self.assertIn("notebooks/flux2_klein_image_only.ipynb", workflow)
        self.assertIn("notebooks/chatterbox_hindi_voice_only.ipynb", workflow)
        self.assertNotIn("notebooks/z_image_chatterbox_production.ipynb", workflow)


if __name__ == "__main__":
    unittest.main()
