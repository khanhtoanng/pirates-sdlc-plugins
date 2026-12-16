"""Normalize usage and dispatch metrics from host JSONL traces."""
import json
from pathlib import Path

from forensics import analyze_trace


INPUT_KEYS = ("input_tokens", "inputTokens", "prompt_tokens", "promptTokens")
OUTPUT_KEYS = ("output_tokens", "outputTokens", "completion_tokens", "completionTokens")
CACHED_KEYS = ("cached_input_tokens", "cachedInputTokens", "cache_read_input_tokens",
               "cacheReadInputTokens", "cache_read_tokens", "cacheReadTokens")
TOTAL_KEYS = ("total_tokens", "totalTokens")
COST_KEYS = ("cost_usd", "costUSD", "total_cost_usd", "totalCostUsd")


def _walk(value):
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from _walk(child)
    elif isinstance(value, list):
        for child in value:
            yield from _walk(child)


def _number(obj, keys):
    for key in keys:
        value = obj.get(key)
        if isinstance(value, (int, float)) and not isinstance(value, bool) and value >= 0:
            return value
    return None


def _parse_lines(trace):
    events = []
    for line in trace.splitlines():
        try:
            event = json.loads(line)
        except (TypeError, ValueError):
            continue
        if isinstance(event, dict):
            events.append(event)
    return events


def _usage_from_object(obj, event_type):
    model_usage = obj.get("modelUsage") or obj.get("model_usage")
    if isinstance(model_usage, dict) and model_usage:
        rows = [(name, value) for name, value in model_usage.items() if isinstance(value, dict)]
        if rows and len(rows) == len(model_usage):
            inputs = [_number(row, INPUT_KEYS) for _, row in rows]
            outputs = [_number(row, OUTPUT_KEYS) for _, row in rows]
            cached = [_number(row, CACHED_KEYS) for _, row in rows]
            costs = [_number(row, COST_KEYS) for _, row in rows]
            return {
                "input_tokens": sum(inputs) if all(v is not None for v in inputs) else None,
                "output_tokens": sum(outputs) if all(v is not None for v in outputs) else None,
                "cached_input_tokens": sum(v or 0 for v in cached) if any(v is not None for v in cached) else None,
                "total_tokens": (sum(inputs) + sum(outputs)
                                 if all(v is not None for v in inputs + outputs) else None),
                "reported_cost_usd": sum(costs) if all(v is not None for v in costs) else None,
                "per_model": {name: {"input_tokens": _number(row, INPUT_KEYS),
                                     "output_tokens": _number(row, OUTPUT_KEYS),
                                     "cached_input_tokens": _number(row, CACHED_KEYS),
                                     "reported_cost_usd": _number(row, COST_KEYS)} for name, row in rows},
                "model": rows[0][0] if len(rows) == 1 else "mixed",
                "usage_source": event_type + ".modelUsage",
            }

    nested_usage = obj.get("usage") or obj.get("token_usage") or obj.get("tokenUsage")
    source = obj
    if isinstance(nested_usage, dict):
        source = nested_usage
    input_tokens = _number(source, INPUT_KEYS)
    output_tokens = _number(source, OUTPUT_KEYS)
    cached_tokens = _number(source, CACHED_KEYS)
    total_tokens = _number(source, TOTAL_KEYS)
    reported_cost = _number(source, COST_KEYS)
    if all(value is None for value in (input_tokens, output_tokens, cached_tokens,
                                        total_tokens, reported_cost)):
        return None
    model = (obj.get("model") or obj.get("model_name") or obj.get("modelName")
             or source.get("model") or source.get("model_name"))
    if total_tokens is None and input_tokens is not None and output_tokens is not None:
        total_tokens = input_tokens + output_tokens
    return {
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "cached_input_tokens": cached_tokens,
        "total_tokens": total_tokens,
        "reported_cost_usd": reported_cost,
        "model": model if isinstance(model, str) else None,
        "usage_source": event_type,
    }


def _event_name(event):
    value = event.get("type") or event.get("event") or event.get("name") or "unknown"
    return str(value).lower()


def extract_usage(trace, host, report=None):
    """Read one authoritative terminal usage record; do not sum repeated snapshots."""
    events = _parse_lines(trace)
    terminal = {
        "claude": {"result"},
        "cursor": {"result", "turn.completed", "response.completed"},
    }.get(host, {"result", "turn.completed"})

    candidates = []
    for event in events:
        name = _event_name(event)
        if name in terminal:
            candidates.append((event, name))
    ordered = list(reversed(candidates)) + [
        (event, _event_name(event)) for event in reversed(events)
        if (event, _event_name(event)) not in candidates
    ]
    usage = None
    for event, name in ordered:
        for item in _walk(event):
            usage = _usage_from_object(item, name)
            if usage:
                break
        if usage:
            break

    if usage is None:
        usage = {
            "input_tokens": None, "output_tokens": None, "cached_input_tokens": None,
            "total_tokens": None, "reported_cost_usd": None, "model": None,
            "usage_source": None,
        }
    # A final model breakdown includes delegated models. A partial trace cannot
    # establish the cost of a whole attempt, even if its last message has usage.
    usage["terminal"] = bool(usage["usage_source"] and usage["usage_source"].split(".modelUsage")[0] in terminal)
    usage["input_tokens_include_cached"] = (False if host == "claude" else None)
    if (usage["input_tokens_include_cached"] is False
            and usage.get("cached_input_tokens") is not None
            and usage.get("total_tokens") is not None):
        usage["total_tokens"] += usage["cached_input_tokens"]
    usage["status"] = ("available" if usage["input_tokens"] is not None
                       and usage["output_tokens"] is not None else
                       "partial" if any(usage[key] is not None for key in
                                        ("input_tokens", "output_tokens", "total_tokens")) else
                       "not_available")

    parent_input_tokens = None
    for event in events:
        event_name = _event_name(event)
        for item in _walk(event):
            parent_usage = item.get("parent_usage")
            if isinstance(parent_usage, dict):
                parent_record = _usage_from_object(
                    {"usage": parent_usage, "model": item.get("model")}, event_name
                )
                if parent_record and parent_record.get("input_tokens") is not None:
                    parent_input_tokens = parent_record["input_tokens"]
            elif item.get("is_parent") is True or item.get("agent_role") in {"parent", "primary"}:
                parent_record = _usage_from_object(item, event_name)
                if parent_record and parent_record.get("input_tokens") is not None:
                    parent_input_tokens = parent_record["input_tokens"]

    assistant_events = {
        "claude": {"assistant"},
        "cursor": {"assistant"},
    }.get(host, {"assistant", "assistant.message"})
    assistant_turns = 0
    for event in events:
        name = _event_name(event)
        if name in assistant_events:
            assistant_turns += 1

    report = report or analyze_trace(trace, host)
    worker_dispatches = report["worker_dispatches"]
    delegated = report["subagent_dispatches"] or report["unlinked_dispatch"]
    if not usage["terminal"] or (delegated and not usage["usage_source"].endswith(".modelUsage")):
        usage.update(status="partial" if usage["terminal"] or usage["status"] == "available" else usage["status"],
                     total_tokens=None, reported_cost_usd=None)
    return {
        "usage": usage,
        "assistant_turns": assistant_turns if assistant_turns else None,
        "worker_dispatches": worker_dispatches,
        "parent_context_input_tokens": parent_input_tokens,
    }


def load_pricing(path):
    if path is None:
        return None
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    if payload.get("schema_version") != 1 or not isinstance(payload.get("models"), dict):
        raise ValueError("pricing file must have schema_version 1 and a models object")
    return payload


def calculate_cost(trace_metrics, pricing):
    usage = trace_metrics["usage"]
    if usage.get("reported_cost_usd") is not None:
        return {"value": usage["reported_cost_usd"], "currency": "USD", "source": "host_reported"}
    if usage.get("status") != "available" or not pricing:
        return {"value": None, "currency": None, "source": "not_available"}
    if usage.get("model") == "mixed" and usage.get("per_model"):
        amounts = [calculate_cost({"usage": {**row, "status": "available", "model": name,
                                   "input_tokens_include_cached": usage["input_tokens_include_cached"]}}, pricing)
                   for name, row in usage["per_model"].items()]
        if any(a["value"] is None or a["currency"] != pricing.get("currency", "USD") for a in amounts):
            return {"value": None, "currency": None, "source": "incomplete_price"}
        return {"value": round(sum(a["value"] for a in amounts), 8), "currency": pricing.get("currency", "USD"),
                "source": "per_model", "pricing_effective_date": pricing.get("effective_date")}
    model = usage.get("model")
    rates = pricing.get("models", {}).get(model)
    if not isinstance(rates, dict):
        return {"value": None, "currency": pricing.get("currency"), "source": "no_matching_price"}
    required = ("input_tokens", "output_tokens")
    if any(usage.get(key) is None for key in required):
        return {"value": None, "currency": pricing.get("currency"), "source": "incomplete_usage"}
    input_rate = rates.get("input_per_million")
    output_rate = rates.get("output_per_million")
    if not all(isinstance(v, (int, float)) and v >= 0 for v in (input_rate, output_rate)):
        return {"value": None, "currency": pricing.get("currency"), "source": "incomplete_price"}
    cached_tokens = usage.get("cached_input_tokens") or 0
    cached_rate = rates.get("cached_input_per_million")
    if cached_tokens and not isinstance(cached_rate, (int, float)):
        return {"value": None, "currency": pricing.get("currency"), "source": "missing_cached_rate"}
    if not cached_tokens:
        cached_rate = input_rate
    include_cached = usage.get("input_tokens_include_cached")
    if cached_tokens and include_cached is None:
        return {"value": None, "currency": pricing.get("currency"), "source": "unknown_cached_token_semantics"}
    billable_input_tokens = (
        max(0, usage["input_tokens"] - cached_tokens) if include_cached else usage["input_tokens"]
    )
    cost = (billable_input_tokens * input_rate + cached_tokens * cached_rate
            + usage["output_tokens"] * output_rate) / 1_000_000
    return {"value": round(cost, 8), "currency": pricing.get("currency", "USD"),
            "source": "pricing_file", "pricing_effective_date": pricing.get("effective_date")}


def aggregate_metrics(turns):
    usage_rows = [item["trace_metrics"]["usage"] for item in turns]
    costs = [item["cost"] for item in turns]
    def total(key):
        values = [row.get(key) for row in usage_rows]
        return sum(values) if values and all(v is not None for v in values) else None
    cost_values = [row.get("value") for row in costs]
    currency_values = {row.get("currency") for row in costs if row.get("value") is not None}
    available_cost = bool(cost_values) and all(value is not None for value in cost_values)
    assistant_values = [item["trace_metrics"].get("assistant_turns") for item in turns]
    worker_values = [item["trace_metrics"].get("worker_dispatches") for item in turns]
    parent_values = [item["trace_metrics"].get("parent_context_input_tokens") for item in turns]
    return {
        "input_tokens": total("input_tokens"),
        "output_tokens": total("output_tokens"),
        "cached_input_tokens": total("cached_input_tokens"),
        "total_tokens": total("total_tokens"),
        "usage_status": ("available" if all(row["status"] == "available" for row in usage_rows)
                         else "partial" if any(row["status"] != "not_available" for row in usage_rows)
                         else "not_available"),
        "cost": {"value": round(sum(cost_values), 8) if available_cost else None,
                 "currency": next(iter(currency_values)) if len(currency_values) == 1 else None,
                 "status": "available" if available_cost and len(currency_values) == 1 else "not_available"},
        "assistant_turns": sum(assistant_values) if assistant_values and all(v is not None for v in assistant_values) else None,
        "worker_dispatches": sum(worker_values) if worker_values and all(v is not None for v in worker_values) else None,
        "parent_context_input_tokens": (
            sum(parent_values) if parent_values and all(v is not None for v in parent_values) else None
        ),
        "accounting_scope": "host trace; subagent usage inclusion depends on host trace semantics",
    }
