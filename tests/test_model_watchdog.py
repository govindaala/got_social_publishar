import io
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

from model_watchdog import heartbeat_interval_seconds, run_with_heartbeat


class ModelWatchdogTests(unittest.TestCase):
    def test_slow_request_is_not_cancelled_and_returns(self):
        output = io.StringIO()
        with redirect_stdout(output):
            result = run_with_heartbeat(
                lambda: "finished",
                label="TEST",
                model="fake-model",
                interval_seconds=1,
            )
        self.assertEqual(result, "finished")
        self.assertIn("MODEL_TEST_RESPONSE_RECEIVED", output.getvalue())

    def test_exception_is_returned_to_caller(self):
        def fail():
            raise RuntimeError("provider error")
        with self.assertRaisesRegex(RuntimeError, "provider error"):
            run_with_heartbeat(
                fail, label="TEST", model="fake-model", interval_seconds=1
            )

    def test_interval_has_safe_default_and_minimum(self):
        with patch.dict("os.environ", {"MODEL_WAIT_HEARTBEAT_SECONDS": "2"}):
            self.assertEqual(heartbeat_interval_seconds(), 10)
        with patch.dict("os.environ", {"MODEL_WAIT_HEARTBEAT_SECONDS": "invalid"}):
            self.assertEqual(heartbeat_interval_seconds(), 60)

    def test_watchdog_emits_wait_reminder_without_cancelling_request(self):
        import threading
        release = threading.Event()
        output = io.StringIO()
        with redirect_stdout(output):
            worker = threading.Thread(
                target=lambda: run_with_heartbeat(
                    lambda: (release.wait(), "finished")[1],
                    label="TEST",
                    model="fake-model",
                    interval_seconds=1,
                ),
                daemon=True,
            )
            worker.start()
            # Wait until the watchdog emits its first reminder.
            for _ in range(30):
                if "MODEL_TEST_WAIT_WATCHDOG" in output.getvalue():
                    break
                threading.Event().wait(0.1)
            self.assertIn("MODEL_TEST_WAIT_WATCHDOG", output.getvalue())
            self.assertTrue(worker.is_alive())
            release.set()
            worker.join(timeout=3)
        self.assertFalse(worker.is_alive())
        self.assertIn("no_timeout_no_cancel_no_duplicate_request", output.getvalue())


if __name__ == "__main__":
    unittest.main()
