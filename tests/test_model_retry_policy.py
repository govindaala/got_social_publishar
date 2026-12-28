import ast
import os
import pathlib
import unittest
from unittest.mock import MagicMock, patch
import z_image_base_pipeline as pipeline

ROOT = pathlib.Path(__file__).resolve().parents[1]


class ModelRetryPolicyTests(unittest.TestCase):
    def test_exhausts_three_attempts_per_configured_model_without_infinite_cycles(self):
        failed = MagicMock()
        failed.models.generate_content.side_effect = RuntimeError("provider overloaded")
        with patch.dict(os.environ, {"GEMINI_API_KEY": "test-key"}, clear=False), \
             patch.object(pipeline, "_gemini_client", side_effect=[failed] * 6), \
             patch.object(pipeline, "run_with_heartbeat", side_effect=lambda call, **kwargs: call()), \
             patch.object(pipeline.time, "sleep") as sleep:
            with self.assertRaisesRegex(RuntimeError, "All configured model routes failed"):
                pipeline._generate_json("test", "UNIT", "storyboard")
        models = [call.kwargs["model"] for call in failed.models.generate_content.call_args_list]
        self.assertEqual(models, ["gemini-3.5-flash"] * 3 + ["gemini-3.5-flash-lite"] * 3)
        self.assertEqual(sleep.call_count, 5)

    def test_transient_429_is_retried_after_ten_seconds(self):
        class QuotaError(RuntimeError):
            code = 429
        failed = MagicMock()
        failed.models.generate_content.side_effect = QuotaError(
            "429 RESOURCE_EXHAUSTED: temporary rate limit; retry after ten seconds."
        )
        with patch.dict(os.environ, {"GEMINI_API_KEY": "test-key"}, clear=False), \
             patch.object(pipeline, "_gemini_client", return_value=failed), \
             patch.object(pipeline, "run_with_heartbeat", side_effect=lambda call, **kwargs: call()), \
             patch.object(pipeline.time, "sleep") as sleep:
            with self.assertRaisesRegex(RuntimeError, "All configured model routes failed"):
                pipeline._generate_json("test", "QUOTA", "legal_research")
        self.assertEqual(failed.models.generate_content.call_count, 6)
        self.assertEqual(sleep.call_count, 5)
        self.assertTrue(all(call.args[0] == 10 for call in sleep.call_args_list))

    def test_hard_quota_skips_model_without_retries_and_falls_back_sequentially(self):
        class QuotaError(RuntimeError):
            code = 429
        flash = MagicMock()
        flash.models.generate_content.side_effect = QuotaError(
            "429 RESOURCE_EXHAUSTED: You exceeded your current quota; check your plan and billing details."
        )
        lite = MagicMock()
        lite.models.generate_content.return_value.text = '{"ok": true}'
        with patch.dict(os.environ, {"GEMINI_API_KEY": "test-key"}, clear=False), \
             patch.object(pipeline, "_gemini_client", side_effect=[flash, lite]), \
             patch.object(pipeline, "run_with_heartbeat", side_effect=lambda call, **kwargs: call()), \
             patch.object(pipeline.time, "sleep") as sleep:
            value, model = pipeline._generate_json("test", "HARD_QUOTA_FALLBACK", "legal_research")
        self.assertEqual(value, {"ok": True})
        self.assertEqual(model, "gemini-3.5-flash-lite")
        self.assertEqual(flash.models.generate_content.call_count, 1)
        self.assertEqual(lite.models.generate_content.call_count, 1)
        self.assertEqual(sleep.call_count, 0)

    def test_hard_quota_on_all_models_stops_after_one_request_per_model(self):
        class QuotaError(RuntimeError):
            code = 429
        flash = MagicMock()
        lite = MagicMock()
        for client in (flash, lite):
            client.models.generate_content.side_effect = QuotaError(
                "429 RESOURCE_EXHAUSTED: You exceeded your current quota; check your plan and billing details."
            )
        with patch.dict(os.environ, {"GEMINI_API_KEY": "test-key"}, clear=False), \
             patch.object(pipeline, "_gemini_client", side_effect=[flash, lite]), \
             patch.object(pipeline, "run_with_heartbeat", side_effect=lambda call, **kwargs: call()), \
             patch.object(pipeline.time, "sleep") as sleep:
            with self.assertRaisesRegex(RuntimeError, "Hard quota exhausted for"):
                pipeline._generate_json("test", "ALL_HARD_QUOTA", "legal_research")
        self.assertEqual(flash.models.generate_content.call_count, 1)
        self.assertEqual(lite.models.generate_content.call_count, 1)
        self.assertEqual(sleep.call_count, 0)

    def test_switches_to_second_model_after_three_failures_on_first(self):
        failed = MagicMock()
        failed.models.generate_content.side_effect = RuntimeError("provider overloaded")
        succeeded = MagicMock()
        succeeded.models.generate_content.return_value.text = '{"ok": true}'
        with patch.dict(os.environ, {"GEMINI_API_KEY": "test-key"}, clear=False), \
             patch.object(pipeline, "_gemini_client", side_effect=[failed, failed, failed, succeeded]), \
             patch.object(pipeline, "run_with_heartbeat", side_effect=lambda call, **kwargs: call()), \
             patch.object(pipeline.time, "sleep"):
            value, model = pipeline._generate_json("test", "FALLBACK", "storyboard")
        self.assertEqual(value, {"ok": True})
        self.assertEqual(model, "gemini-3.5-flash-lite")
        self.assertEqual(failed.models.generate_content.call_count, 3)
        self.assertEqual(succeeded.models.generate_content.call_count, 1)

    def test_client_has_two_minute_timeout_and_no_hidden_sdk_retries(self):
        with patch.dict(os.environ, {"GEMINI_API_KEY": "test-key"}, clear=False), \
             patch.object(pipeline.genai, "Client") as client:
            pipeline._gemini_client()
        options = client.call_args.kwargs["http_options"]
        self.assertEqual(options.timeout, 60000)
        self.assertEqual(options.retry_options.attempts, 1)


    def test_article1_worker_uses_bounded_base_retries_without_unbounded_wrappers(self):
        source = (ROOT / "constitution_article1_edge_worker.py").read_text(encoding="utf-8")
        base = (ROOT / "z_image_base_pipeline.py").read_text(encoding="utf-8")
        self.assertNotIn("_generate_json_forever", source)
        self.assertNotIn("_exa_search_forever", source)
        self.assertIn("for attempt in range(1, 4)", base)
        self.assertIn("time.sleep(10)", base)
        self.assertIn("HARD_QUOTA_STOP", base)


class GeminiOnlyRoutingTests(unittest.TestCase):
    def test_every_task_uses_the_same_two_models_in_order(self):
        expected = [("gemini", "gemini-3.5-flash"), ("gemini", "gemini-3.5-flash-lite")]
        for task in ("research_review", "narration", "storyboard", "image_prompt",
                     "image_prompt_review", "image_prompt_revision", "qa"):
            with self.subTest(task=task):
                self.assertEqual(pipeline._model_routes(task), expected)

    def test_nvidia_and_other_provider_keys_are_not_required(self):
        with patch.dict(os.environ, {"GEMINI_API_KEY": "g-key", "NVIDIA_API_KEY": "", "MISTRAL_API_KEY": "m-key"}, clear=True):
            self.assertEqual(pipeline._model_routes("storyboard"),
                [("gemini", "gemini-3.5-flash"), ("gemini", "gemini-3.5-flash-lite")])



    def test_editing_plan_retry_loop_is_bounded_and_uses_heartbeat(self):
        source = (ROOT / "z_image_base_pipeline.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        function = next(node for node in tree.body
                        if isinstance(node, ast.FunctionDef)
                        and node.name == "create_gemini_editing_plan")
        self.assertFalse(any(isinstance(node, ast.While) for node in ast.walk(function)))
        rendered = ast.get_source_segment(source, function)
        self.assertIn("for attempt in range(1,4)", rendered)
        self.assertIn('label="EDITING_PLAN"', rendered)
        self.assertIn("time.sleep(10)", rendered)

    def test_checkpoint_path_selection_prefers_latest_prior_run(self):
        from z_image_base_pipeline import _latest_checkpoint_paths
        paths = [
            "runs/51890000000/constitution_article_3_episode.json",
            "runs/51908875601/constitution_article_3_episode.json",
            "runs/51900000000/constitution_article_3_qa_note_01.json",
            "runs/51915857353/other.json",
        ]
        self.assertEqual(
            _latest_checkpoint_paths(paths, "constitution_article_3_episode.json"),
            [
                "runs/51908875601/constitution_article_3_episode.json",
                "runs/51890000000/constitution_article_3_episode.json",
            ],
        )

if __name__ == "__main__":
    unittest.main()
