import unittest

from usage import aggregate_metrics, calculate_cost, extract_usage


class UsageTests(unittest.TestCase):
    def test_claude_model_usage_extracts_tokens_model_and_reported_cost(self):
        trace = '{"type":"result","modelUsage":{"claude-sonnet-5-5":{"inputTokens":100,"outputTokens":40,"cacheReadInputTokens":20,"costUSD":0.012}}}\n'
        metrics = extract_usage(trace, "claude")
        usage = metrics["usage"]
        self.assertEqual(usage["input_tokens"], 100)
        self.assertEqual(usage["output_tokens"], 40)
        self.assertEqual(usage["cached_input_tokens"], 20)
        self.assertEqual(usage["model"], "claude-sonnet-5-5")
        self.assertEqual(usage["reported_cost_usd"], 0.012)
        self.assertFalse(usage["input_tokens_include_cached"])
        self.assertFalse(usage["input_tokens_include_cached"])

    def test_codex_turn_usage_and_dispatch_metrics(self):
        trace = (
            '{"type":"item.completed","item":{"type":"agent_message","text":"done"}}\n'
            '{"type":"turn.completed","usage":{"input_tokens":120,"output_tokens":60,"cached_input_tokens":20},"model":"gpt-test"}\n'
        )
        metrics = extract_usage(trace, "codex")
        self.assertEqual(metrics["usage"]["total_tokens"], 180)
        self.assertTrue(metrics["usage"]["input_tokens_include_cached"])
        self.assertTrue(metrics["usage"]["input_tokens_include_cached"])
        self.assertEqual(metrics["assistant_turns"], 1)
        self.assertEqual(metrics["worker_dispatches"], 0)


    def test_explicit_parent_usage_is_reported_separately(self):
        trace = '{"type":"result","usage":{"input_tokens":150,"output_tokens":30},"parent_usage":{"input_tokens":90}}'
        metrics = extract_usage(trace, "claude")
        self.assertEqual(metrics["parent_context_input_tokens"], 90)


    def test_explicit_parent_usage_is_reported_separately(self):
        trace = '{"type":"result","usage":{"input_tokens":150,"output_tokens":30},"parent_usage":{"input_tokens":90}}'
        metrics = extract_usage(trace, "claude")
        self.assertEqual(metrics["parent_context_input_tokens"], 90)

    def test_cached_tokens_use_host_reported_semantics_for_cost(self):
        pricing = {
            "schema_version": 1, "currency": "USD",
            "models": {"test-model": {
                "input_per_million": 2.0,
                "cached_input_per_million": 0.5,
                "output_per_million": 10.0,
            }},
        }
        claude = extract_usage(
            '{"type":"result","model":"test-model","usage":{"input_tokens":1000000,"output_tokens":100000,"cached_input_tokens":200000}}',
            "claude",
        )
        codex = extract_usage(
            '{"type":"turn.completed","model":"test-model","usage":{"input_tokens":1000000,"output_tokens":100000,"cached_input_tokens":200000}}',
            "codex",
        )
        self.assertEqual(calculate_cost(claude, pricing)["value"], 3.1)
        self.assertEqual(calculate_cost(codex, pricing)["value"], 2.7)

    def test_parent_context_usage_aggregates_only_when_explicit(self):
        metrics = extract_usage(
            '{"type":"result","usage":{"input_tokens":100,"output_tokens":20},"parent_usage":{"input_tokens":70}}',
            "claude",
        )
        summary = aggregate_metrics([{"trace_metrics": metrics,
                                      "cost": {"value": 0.01, "currency": "USD"}}])
        self.assertEqual(summary["parent_context_input_tokens"], 70)

    def test_missing_usage_is_not_invented(self):
        metrics = extract_usage('{"type":"result","result":"done"}\n', "claude")
        self.assertEqual(metrics["usage"]["status"], "not_available")
        self.assertIsNone(metrics["usage"]["total_tokens"])

    def test_cost_can_use_explicit_pricing_file_rates(self):
        metrics = extract_usage(
            '{"type":"result","model":"claude-sonnet-5-5","usage":{"input_tokens":1000000,"output_tokens":100000}}',
            "claude",
        )
        pricing = {
            "schema_version": 1,
            "currency": "USD",
            "effective_date": "2026-12-04",
            "models": {"claude-sonnet-5-5": {
                "input_per_million": 2.0, "output_per_million": 10.0
            }},
        }
        cost = calculate_cost(metrics, pricing)
        self.assertEqual(cost["value"], 3.0)
        self.assertEqual(cost["source"], "pricing_file")

    def test_aggregate_requires_complete_usage_for_total(self):
        first = {"trace_metrics": extract_usage(
            '{"type":"result","usage":{"input_tokens":10,"output_tokens":5}}', "claude"),
            "cost": {"value": 0.1, "currency": "USD"}}
        second = {"trace_metrics": extract_usage('{"type":"result"}', "claude"),
                  "cost": {"value": None, "currency": None}}
        summary = aggregate_metrics([first, second])
        self.assertEqual(summary["usage_status"], "partial")
        self.assertIsNone(summary["total_tokens"])
        self.assertEqual(summary["cost"]["status"], "not_available")


if __name__ == "__main__":
    unittest.main()
