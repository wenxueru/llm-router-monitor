"""Shared worker snapshot reads under file replacement and partial reporting."""

import gzip
import json
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import call, patch

from router_monitor.collection.snapshot import WorkerSnapshot


class WorkerSnapshotTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "workers.json.gz"
        self.source = WorkerSnapshot(self.path, "run", {"a": "alpha", "b": "beta", "c": "alpha"})
        self.text = "sglang:num_running_reqs 3\n"
        clock = patch("router_monitor.collection.snapshot.time.time", return_value=100)
        clock.start()
        self.addCleanup(clock.stop)

    def publish(self, **overrides):
        data = {
            "sid": "run",
            "at": 99,
            "models": {"a": "alpha", "b": "beta", "c": "alpha"},
            "metrics": {"a": self.text, "b": self.text, "c": self.text},
        }
        self.path.write_bytes(gzip.compress(json.dumps({**data, **overrides}).encode()))

    def test_reopens_after_missing_truncated_and_malformed_files(self):
        replacements = iter([
            gzip.compress(b"{}")[:-5],
            gzip.compress(b"{"),
            gzip.compress(b'{"sid":"run","at":99,"models":{},"metrics":[]}'),
        ])

        def replace(_delay):
            blob = next(replacements, None)
            if blob is None:
                self.publish()
            else:
                self.path.write_bytes(blob)

        with patch.object(self.source.stop, "wait", side_effect=replace):
            self.assertEqual(self.source.read(["a", "b"]), {"a": self.text, "b": self.text})

    def test_failure_is_bounded_and_does_not_reuse_previous_metrics(self):
        self.publish()
        self.assertEqual(self.source.read(["a"]), {"a": self.text})
        self.path.unlink()
        with patch.object(self.source.stop, "wait", return_value=False) as wait, self.assertLogs(level="WARNING"):
            self.assertEqual(self.source.read(["a"]), {})
            self.assertEqual(wait.call_args_list, [call(0.1), call(0.25), call(0.5), call(0.5)])

    def test_model_changes_during_retry_apply_on_the_next_poll(self):
        models = {"a": "alpha", "b": "beta"}
        source = WorkerSnapshot(self.path, "run", models)

        def refresh(_delay):
            models.pop("a")
            models["b"] = "other"
            self.publish()

        with patch.object(source.stop, "wait", side_effect=refresh):
            self.assertEqual(source.read(["a", "b"]), {"a": self.text, "b": self.text})
        self.assertEqual(source.read(["a", "b"]), {})

    def test_deeply_nested_json_can_be_replaced_during_retry(self):
        depth = sys.getrecursionlimit() + 1
        self.path.write_bytes(gzip.compress(b"[" * depth + b"]" * depth))
        with patch.object(self.source.stop, "wait", side_effect=lambda delay: self.publish()):
            self.assertEqual(self.source.read(["a"]), {"a": self.text})

    def test_wrong_session_and_out_of_window_samples_are_skipped_immediately(self):
        for invalid in ({"sid": "previous"}, {"at": 76}, {"at": 105}):
            with self.subTest(invalid=invalid), patch.object(self.source.stop, "wait") as wait:
                self.publish(**invalid)
                self.assertEqual(self.source.read(["a"]), {})
                wait.assert_not_called()

    def test_missing_malformed_and_mismatched_workers_are_isolated(self):
        self.publish(models={"a": "alpha", "b": "other", "c": "alpha"}, metrics={"a": self.text, "b": self.text, "c": None})
        self.assertEqual(self.source.read(["a", "b", "c"]), {"a": self.text})
        self.publish(metrics={"a": "  ", "b": self.text})
        self.assertEqual(self.source.read(["a", "b", "c"]), {"b": self.text})

    def test_local_only_and_cancelled_polls_skip_file_access(self):
        with patch.object(Path, "read_bytes") as read:
            self.assertEqual(self.source.read([]), {})
            self.assertEqual(self.source.read(["local"]), {})
            self.source.stop.set()
            self.assertEqual(self.source.read(["a"]), {})
            read.assert_not_called()

    def test_shutdown_interrupts_retry(self):
        with patch.object(self.source.stop, "wait", return_value=True) as wait:
            self.assertEqual(self.source.read(["a"]), {})
            wait.assert_called_once_with(0.1)
