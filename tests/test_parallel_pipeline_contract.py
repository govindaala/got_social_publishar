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

    def test_workflow_runs_both_gpu_jobs_in_parallel_after_prepare(self):
        workflow = WORKFLOW.read_text(encoding="utf-8")
        self.assertIn("  image-generation:\n    needs: [prepare, submit-kaggle]", workflow)
        self.assertIn("  voice-generation:\n    needs: [prepare, submit-kaggle]", workflow)
        self.assertRegex(workflow, r"render:\n\s+needs: \[prepare, image-generation, voice-generation\]")
        self.assertIn("notebooks/flux2_klein_image_only.ipynb", workflow)
        self.assertIn("notebooks/chatterbox_hindi_voice_only.ipynb", workflow)
        self.assertIn("got-political-images-", workflow)
        self.assertIn("got-political-voice-", workflow)

    def test_storyboard_is_preserved_for_shot_level_renderer(self):
        workflow = WORKFLOW.read_text(encoding="utf-8")
        self.assertIn("script['visual_plan']=package['visual_plan']", workflow)
        self.assertIn("p.render(script,assets,wav)", workflow)

    def test_preflight_joins_notebook_cells_with_real_newlines(self):
        workflow = WORKFLOW.read_text(encoding="utf-8")
        self.assertIn(r"code='\n'.join", workflow)
        self.assertNotIn(r"code='\\n'.join", workflow)


    def test_render_does_not_copy_mp4_onto_itself(self):
        workflow = WORKFLOW.read_text(encoding="utf-8")
        self.assertIn("video=p.render(script,assets,wav)", workflow)
        self.assertIn("PARALLEL_RENDER_COMPLETE", workflow)
        self.assertNotIn("shutil.copy2(video,p.OUT/'final_space_reel.mp4')", workflow)


    def test_renderer_uses_only_render_stage_srt_for_hindi_subtitles(self):
        source = (ROOT / "z_image_base_pipeline.py").read_text(encoding="utf-8")
        render_source = source[source.index("def render("):source.index("\ndef main():", source.index("def render("))]
        self.assertIn("subtitles=filename=", render_source)
        self.assertIn("narration.srt", render_source)
        self.assertNotIn("drawtext=", render_source)
        self.assertIn("HINDI_SRT_SUBTITLES_BURNED_IN_AT_RENDER", render_source)

    def test_parallel_render_receives_research_and_collects_original_evidence(self):
        workflow = WORKFLOW.read_text(encoding="utf-8")
        self.assertIn("parallel_input/research.json", workflow)
        self.assertIn("research=json.loads((root/'research.json')", workflow)
        self.assertIn("p.collect_media_for_scenes(script,research)", workflow)
        self.assertIn("playwright install --with-deps chromium", workflow)

    def test_media_renderer_can_choose_relevant_public_video_and_keep_article_collage(self):
        source = (ROOT / "z_image_base_pipeline.py").read_text(encoding="utf-8")
        self.assertIn('desired_video_count=1 if kind=="image" else 2', source)
        self.assertIn('x.get("media_type") in {kind,"video"}', source)
        self.assertIn("is_article_screenshot_collage", source)

    def test_canonical_workflow_is_the_only_full_production_dispatch_path(self):
        workflow = WORKFLOW.read_text(encoding="utf-8")
        self.assertIn("workflow_dispatch:", workflow)
        self.assertIn("notebooks/flux2_klein_image_only.ipynb", workflow)
        self.assertIn("notebooks/chatterbox_hindi_voice_only.ipynb", workflow)
        self.assertNotIn("notebooks/z_image_chatterbox_production.ipynb", workflow)


if __name__ == "__main__":
    unittest.main()
