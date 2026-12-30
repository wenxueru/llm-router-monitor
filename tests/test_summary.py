"""Cover missing measurements, physical worker grouping, and complete DP coverage."""

import unittest

from router_monitor.collection.summary import summarize_workers


class SummaryTests(unittest.TestCase):
    def test_partial_dp_loads_and_unhealthy_hosts_are_visible(self):
        registry = [
            {"url": "http://a@0", "is_healthy": True, "load": 1},
            {"url": "http://a@1", "is_healthy": False, "load": 0},
            {"url": "http://b", "is_healthy": False, "load": 0},
        ]
        snapshot = {
            "by_model": {"m": ["http://a"]},
            "details": {
                "http://a": {
                    "metrics_ok": True,
                    "running": 0,
                    "waiting": 2,
                    "dp_loads": [{"dp_rank": 0}],
                    "prefill_tokens": 100,
                    "counter_window": {"ttft_mean_ms": 100, "ttft_mean_ms_count": 2},
                },
            },
        }
        result = summarize_workers(snapshot, registry)
        summary = result["summary"]
        self.assertEqual(len(result["worker_rows"]), 2)
        self.assertIsNone(summary["prefill_tokens"])
        self.assertEqual(summary["running"], 0)
        self.assertEqual(summary["unhealthy_workers"], 2)
        self.assertEqual(summary["unhealthy_ranks"], 2)
        self.assertEqual(result["by_model_stats"]["m"]["unhealthy_ranks"], 1)
        self.assertEqual(summary["coverage"]["running"], 1)
        self.assertIsNone(summary["balance"]["max_mean"])
        self.assertEqual(summary["ttft_mean_ms"], 100)
        self.assertIsNone(summary["itl_ms"])

    def test_model_trends_share_aggregation_without_mixing_models_or_missing_data(self):
        registry = [
            {"url": f"http://{host}", "is_healthy": True, "model_id": model}
            for host, model in [("a1", "a"), ("a2", "a"), ("b", "b"), ("missing", "missing")]
        ]
        snapshot = {
            "by_model": {"a": ["http://a1", "http://a2"], "b": ["http://b"], "missing": ["http://missing"]},
            "details": {
                "http://a1": {
                    "metrics_ok": True,
                    "running": 1,
                    "waiting": 0,
                    "gen_tps": 100,
                    "kv_pct": 20,
                    "swa_pct": 5,
                    "success_pct": 100,
                    "hit_cached_tokens": 10,
                    "hit_prompt_tokens": 100,
                    "counter_window": {"ttft_mean_ms": 100, "ttft_mean_ms_count": 1, "abort_rate": 0.5},
                    "dp_metrics": [{"batch_hit_pct": 80}],
                },
                "http://a2": {
                    "metrics_ok": True,
                    "running": 3,
                    "waiting": 2,
                    "gen_tps": 300,
                    "kv_pct": 70,
                    "swa_pct": 10,
                    "success_pct": 80,
                    "hit_cached_tokens": 270,
                    "hit_prompt_tokens": 300,
                    "counter_window": {"ttft_mean_ms": 400, "ttft_mean_ms_count": 3, "abort_rate": 1},
                    "dp_metrics": [{"batch_hit_pct": 40}],
                },
                "http://b": {
                    "metrics_ok": True,
                    "running": 10,
                    "waiting": 5,
                    "gen_tps": 900,
                    "counter_window": {"ttft_mean_ms": 900, "ttft_mean_ms_count": 100},
                },
            },
        }
        result = summarize_workers(snapshot, registry)
        a, b, missing = (result["by_model_stats"][name] for name in ("a", "b", "missing"))
        self.assertAlmostEqual(result["summary"]["ttft_mean_ms"], (100 + 400 * 3 + 900 * 100) / 104)
        self.assertEqual(result["summary"]["hit_pct"], 70)
        self.assertEqual(a["running"], 4)
        self.assertEqual(a["waiting"], 2)
        self.assertEqual(a["tps"], 400)
        self.assertEqual(a["ttft_mean_ms"], 325)
        self.assertEqual(a["abort_rate"], 1.5)
        self.assertEqual(a["hit_pct"], 70)
        self.assertEqual(a["batch_hit_min_pct"], 40)
        self.assertEqual(a["kv_pct"], 70)
        self.assertEqual(a["swa_pct"], 10)
        self.assertEqual(a["success_pct"], 80)
        self.assertEqual(b["running"], 10)
        self.assertEqual(b["ttft_mean_ms"], 900)
        for field in ("running", "tps", "ttft_mean_ms", "hit_pct", "abort_rate"):
            self.assertIsNone(missing[field], field)

    def test_service_health_is_independent_of_sglang_request_warnings(self):
        for level, registered, expected in [
            (0, True, "healthy"),
            (1, True, "unhealthy"),
            (89, True, "unhealthy"),
            (90, True, "healthy"),
            (99.9, True, "healthy"),
            (100, True, "unhealthy"),
            (91, False, "unhealthy"),
            (91, None, "unknown"),
            (0, None, "unknown"),
            (None, True, "healthy"),
            (None, None, "unknown"),
        ]:
            with self.subTest(level=level, registered=registered):
                registry = [{"url": "http://a@0", "is_healthy": registered}]
                detail = {"metrics_ok": True, "health_level": level, "success_pct": 70}
                snapshot = {"by_model": {"m": ["http://a"]}, "details": {"http://a": detail}}
                result = summarize_workers(snapshot, registry)
                row = result["worker_rows"][0]
                self.assertEqual(row["status"], expected)
                self.assertEqual(row["unhealthy_ranks"], int(registered is False))
                self.assertEqual(result["summary"][expected + "_workers"], 1)
                self.assertEqual(result["by_model_stats"]["m"][expected + "_workers"], 1)

    def test_unknown_rank_and_manual_worker_do_not_infer_health_from_request_success(self):
        registry = [
            {"url": "http://a@0", "is_healthy": True},
            {"url": "http://a@1", "is_healthy": None},
            {"url": "http://b", "is_healthy": None, "rank_health_known": False},
        ]
        details = {
            "http://a": {"metrics_ok": True, "health_level": 0},
            "http://b": {"metrics_ok": True, "success_pct": 70},
        }
        snapshot = {"by_model": {"m": list(details)}, "details": details}
        summary = summarize_workers(snapshot, registry)["summary"]
        self.assertEqual(summary["unknown_workers"], 2)
        self.assertIsNone(summary["unhealthy_ranks"])
        details["http://b"]["health_level"] = 92
        self.assertEqual(summarize_workers(snapshot, registry)["summary"]["healthy_workers"], 1)

    def test_lost_registry_does_not_look_like_an_empty_healthy_fleet(self):
        result = summarize_workers({"by_model": {}, "details": {}, "registry_ok": False}, [])
        self.assertIsNone(result["summary"]["workers"])
        self.assertIsNone(result["summary"]["unhealthy_workers"])

    def test_complete_loads_supply_request_counts_when_gauges_are_missing(self):
        registry = [{"url": "http://a@0", "is_healthy": True}]
        snapshot = {
            "by_model": {},
            "details": {
                "http://a": {
                    "metrics_ok": True,
                    "dp_loads": [{"dp_rank": 0, "num_running_reqs": 3, "num_waiting_reqs": 2}],
                }
            },
        }
        result = summarize_workers(snapshot, registry)
        self.assertEqual(result["summary"]["running"], 3)
        self.assertEqual(result["summary"]["waiting"], 2)
