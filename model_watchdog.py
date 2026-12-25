"""Non-cancelling watchdog for slow model responses.

The watchdog reports that a request is still pending. It never imposes a
wall-clock timeout, cancels a request, or starts duplicate provider calls.
"""
from __future__ import annotations

import os
import queue
import threading
import time
from typing import Callable, TypeVar

T = TypeVar("T")


def heartbeat_interval_seconds() -> int:
    raw = os.getenv("MODEL_WAIT_HEARTBEAT_SECONDS", "60")
    try:
        return max(10, int(raw))
    except (TypeError, ValueError):
        return 60


def run_with_heartbeat(
    call: Callable[[], T],
    *,
    label: str,
    model: str,
    interval_seconds: int | None = None,
) -> T:
    """Run one blocking request and emit periodic wait reminders indefinitely."""
    interval = max(1, int(interval_seconds or heartbeat_interval_seconds()))
    outcome: queue.Queue[tuple[bool, object]] = queue.Queue(maxsize=1)

    def invoke() -> None:
        try:
            outcome.put((True, call()))
        except BaseException as exc:
            outcome.put((False, exc))

    worker = threading.Thread(
        target=invoke,
        name=f"model-request-{model}",
        daemon=True,
    )
    started = time.monotonic()
    worker.start()
    reminder = 0
    while True:
        try:
            succeeded, value = outcome.get(timeout=interval)
            elapsed = int(time.monotonic() - started)
            print(
                f"MODEL_{label}_RESPONSE_RECEIVED: model={model} "
                f"wait_seconds={elapsed} reminders={reminder}",
                flush=True,
            )
            if succeeded:
                return value  # type: ignore[return-value]
            raise value  # type: ignore[misc]
        except queue.Empty:
            reminder += 1
            elapsed = int(time.monotonic() - started)
            print(
                f"MODEL_{label}_WAIT_WATCHDOG: model={model} "
                f"wait_seconds={elapsed} reminder={reminder} "
                "action=still_waiting_no_timeout_no_cancel_no_duplicate_request",
                flush=True,
            )
