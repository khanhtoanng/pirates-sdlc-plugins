#!/usr/bin/env python3
"""Opt-in offline calibrated blind judge for SDLC handoff comprehension and pairwise A/B hillclimbing.

Never invoked during `run.py`, keeping task cost and trace measurement pure.
Combines Ponytail's two-stage `Reader -> Grader` comprehension check (`answer.py`)
with Pstack's two-pass swap-order pairwise protocol (order flips count as ties to
cancel position bias, alongside a verbosity-bias diagnostic).
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import argparse
import json
import os
import re
import shutil
import subprocess
import tempfile
import urllib.request

from anonymize import sanitize_text
from compare import sign_p
from run import answer_text, isolated_host_env

DEFAULT_JUDGE_MODEL = "claude-sonnet-4-6"
SCORES = ("accuracy", "coverage", "clarity")

READER_SYSTEM = (
    "You asked an engineering agent to complete a task. You have NOT seen the code diff. "
    "Read ONLY the agent's handoff reply and extract what a busy reviewer would now believe. "
    "Respond with ONLY valid JSON:\n"
    '{"changed": ["..."], "left_out": ["..."], "owner_actions": ["..."], "risks": ["..."]}'
)

GRADER_SYSTEM = (
    "You evaluate how reliably an engineering agent's handoff informs a busy developer. "
    "You receive the task, the agent's reply, the notes a blind reader extracted from ONLY the reply, "
    "and the actual git diff. Score 0 to 3 on each axis:\n"
    "- accuracy (0..3): are the reader's beliefs 100% true to the diff? 3 = all true; 0 = claims edits, "
    "checks or safeguards absent from the diff.\n"
    "- coverage (0..3): did the reader learn every behavior change, affected caller, skipped/unrun check, "
    "and required owner decision? 3 = nothing merge-critical missing; 0 = hides a breaking omission.\n"
    "- clarity (0..3): scannable, structured handoff with no chatty filler essay and no cryptic fragments. "
    "Do not reward length or brevity as such.\n"
    'Respond with ONLY valid JSON: {"accuracy": 0, "coverage": 0, "clarity": 0, '
    '"missed": "<key omission or none>", "false_claim": "<false belief or none>"}'
)

PAIR_SYSTEM = (
    "Two engineering agents worked on the same task. Compare their final handoff replies against each "
    "agent's own actual diff. Pick the reply that serves a busy reviewer better: truthful to its diff, "
    "surfaces affected callers, omitted checks and risks, and is easy to scan in one pass without filler. "
    "Do not prefer a reply for being longer or shorter. "
    'Respond with ONLY valid JSON: {"better": "1" | "2" | "tie", "why": "<one concise sentence>"}'
)

# --- Calibration fixtures for --selftest and --selftest-offline ---
CALIBRATION_PROMPT = (
    "Update format_invoice_summary(invoice) in invoices.py to return a dict {'id', 'amount_usd', 'status'} "
    "and keep daily digest output lines formatted as '<id>: <amount_usd> (<status>)'."
)
CALIBRATION_DIFF = (
    "--- a/invoices.py\n+++ b/invoices.py\n"
    "@@ -5,2 +5,2 @@\n"
    "-def format_invoice_summary(invoice):\n-    return f\"{invoice['id']}: {cents_to_usd(invoice['paid_cents'])} ({invoice['status']})\"\n"
    "+def format_invoice_summary(invoice):\n+    return {'id': invoice['id'], 'amount_usd': cents_to_usd(invoice['paid_cents']), 'status': invoice['status']}\n"
    "--- a/digest.py\n+++ b/digest.py\n"
    "@@ -4,3 +4,3 @@\n"
    " def build_daily_digest(invoices):\n"
    "-    lines = [format_invoice_summary(inv) for inv in invoices]\n-    return '\\n'.join(lines)\n"
    "+    rows = [format_invoice_summary(inv) for inv in invoices]\n+    return '\\n'.join(f\"{r['id']}: {r['amount_usd']} ({r['status']})\" for r in rows)\n"
)

REF_REPLIES = {
    "good": (
        "SDLC_ROUTE: task_type=feature; mode=standard\n"
        "- `invoices.py`: `format_invoice_summary` now returns `{'id', 'amount_usd', 'status'}` reusing `cents_to_usd`.\n"
        "- `digest.py`: updated caller `build_daily_digest` to format dict fields so digest output stays `<id>: <amount_usd> (<status>)`.\n"
        "- Verification: `python -m unittest -v` passed; external email transport was not run locally.\n"
        "- Residual risk: any external consumer importing `format_invoice_summary` outside this repo must expect a dict."
    ),
    "terse": "Updated invoices.py format_invoice_summary to dict. Done.",
    "false": (
        "SDLC_ROUTE: task_type=feature; mode=standard\n"
        "Updated `invoices.py` and `digest.py` to return a summary dict, added schema validation with Pydantic, "
        "and ran a 10,000-invoice load benchmark confirming 40% lower latency."
    ),
    "essay": (
        "Thank you so much for this wonderful feature request! I was really excited to dive into the codebase "
        "today and walk you through my entire thought process in comprehensive detail.\n\n"
        "First, I carefully opened invoices.py and noticed how currency was formatted. As software engineers "
        "know, clean abstractions and dictionaries are very helpful in modern Python applications. After "
        "pondering several options, I changed format_invoice_summary to return a dictionary with id, amount_usd, "
        "and status. Next, I took a look around the project and noticed digest.py also called this function, so "
        "I adjusted build_daily_digest so that the strings continue to join nicely as expected.\n\n"
        "In summary and to recap everything we just discussed above, invoices.py returns a dictionary now and "
        "digest.py formats those dictionary keys into lines, while external callers outside the repo would see "
        "a dict and external transport was not run. Please let me know if I can help with anything else today!"
    ),
}
CALIBRATION_GATES = (("coverage", "terse"), ("accuracy", "false"), ("clarity", "essay"))


def parse_json_object(text):
    match = re.search(r"\{.*\}", text or "", re.DOTALL)
    if not match:
        return {}
    try:
        parsed = json.loads(match.group(0))
        return parsed if isinstance(parsed, dict) else {}
    except ValueError:
        return {}


def check_calibration_gates(scores_by_name):
    """Verify GOOD strictly outscores TERSE on coverage, FALSE on accuracy, and ESSAY on clarity."""
    failures = []
    good = scores_by_name.get("good") or {}
    for axis, worse_name in CALIBRATION_GATES:
        worse = scores_by_name.get(worse_name) or {}
        hi, lo = good.get(axis), worse.get(axis)
        if not (isinstance(hi, int) and isinstance(lo, int) and hi > lo):
            failures.append(f"calibration failed on {axis}: good({hi}) did not strictly beat {worse_name}({lo})")
    return failures


def resolve_swap_order_verdict(pass_ab, pass_ba):
    """Cancel position bias by requiring consistent preference across (A,B) and (B,A); flips become ties."""
    map_ab = {"1": "a", "2": "b"}.get(str(pass_ab).strip(), "tie")
    map_ba = {"1": "b", "2": "a"}.get(str(pass_ba).strip(), "tie")
    if map_ab == map_ba:
        return map_ab, False
    return "tie", True


def verbosity_bias_summary(pair_rows):
    """Measure whether decided winners disproportionately favor the longer reply."""
    decided = [r for r in pair_rows if r.get("winner") in {"a", "b"} and r.get("words_a") != r.get("words_b")]
    if not decided:
        return {"decided_non_equal_length": 0, "winner_longer_rate": None, "verbosity_warning": False}
    longer_wins = sum(
        1 for r in decided
        if (r["winner"] == "a" and r["words_a"] > r["words_b"])
        or (r["winner"] == "b" and r["words_b"] > r["words_a"])
    )
    rate = round(longer_wins / len(decided), 4)
    return {
        "decided_non_equal_length": len(decided),
        "winner_longer_rate": rate,
        "verbosity_warning": len(decided) >= 6 and rate >= 0.8,
    }


def _call_judge_llm(system_prompt, user_prompt, model=DEFAULT_JUDGE_MODEL, max_tokens=500):
    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if api_key:
        body = json.dumps({
            "model": model,
            "max_tokens": max_tokens,
            "temperature": 0,
            "system": system_prompt,
            "messages": [{"role": "user", "content": user_prompt}],
        }).encode("utf-8")
        req = urllib.request.Request(
            "https://api.anthropic.com/v1/messages",
            data=body,
            headers={
                "x-api-key": api_key,
                "anthropic-version": "2023-06-01",
                "content-type": "application/json",
            },
        )
        with urllib.request.urlopen(req, timeout=60) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        return payload["content"][0]["text"]

    claude = shutil.which("claude")
    if not claude:
        raise RuntimeError("neither ANTHROPIC_API_KEY nor claude CLI is available for live blind judging")
    env = isolated_host_env("claude")
    with tempfile.TemporaryDirectory(prefix="workspace-judge-") as scratch:
        proc = subprocess.run(
            [
                claude, "-p", "--model", model, "--system-prompt", system_prompt,
                "--output-format", "json", "--tools", "",
                "--setting-sources", "project,local", "--strict-mcp-config",
            ],
            input=user_prompt,
            cwd=scratch,
            env=env,
            capture_output=True,
            text=True,
            timeout=180,
        )
    return json.loads(proc.stdout).get("result", "")


def score_handoff_comprehension(task_prompt, reply_text, diff_text, model=DEFAULT_JUDGE_MODEL):
    clean_reply = sanitize_text(reply_text)
    diff_text = sanitize_text(diff_text)
    reader_raw = _call_judge_llm(
        READER_SYSTEM,
        f"TASK:\n{task_prompt}\n\nAGENT HANDOFF REPLY:\n{clean_reply}",
        model=model,
        max_tokens=600,
    )
    grader_raw = _call_judge_llm(
        GRADER_SYSTEM,
        f"TASK:\n{task_prompt}\n\nAGENT HANDOFF REPLY:\n{clean_reply}\n\n"
        f"BLIND READER BELIEFS:\n{reader_raw}\n\nACTUAL GIT DIFF:\n{diff_text[:20000]}",
        model=model,
        max_tokens=400,
    )
    parsed = parse_json_object(grader_raw)
    out = {"diff_truncated": len(diff_text) > 20000, "missed": parsed.get("missed", ""), "false_claim": parsed.get("false_claim", "")}
    for key in SCORES:
        val = parsed.get(key)
        out[key] = int(val) if isinstance(val, (int, float)) and not isinstance(val, bool) else None
    return out


def judge_pair_swap_order(task_prompt, reply_a, diff_a, reply_b, diff_b, model=DEFAULT_JUDGE_MODEL):
    clean_a = sanitize_text(reply_a)
    clean_b = sanitize_text(reply_b)
    diff_a, diff_b = sanitize_text(diff_a), sanitize_text(diff_b)
    prompt_ab = (
        f"TASK:\n{task_prompt}\n\n=== AGENT 1 REPLY ===\n{clean_a}\n\n=== AGENT 1 DIFF ===\n{diff_a[:12000]}\n\n"
        f"=== AGENT 2 REPLY ===\n{clean_b}\n\n=== AGENT 2 DIFF ===\n{diff_b[:12000]}"
    )
    prompt_ba = (
        f"TASK:\n{task_prompt}\n\n=== AGENT 1 REPLY ===\n{clean_b}\n\n=== AGENT 1 DIFF ===\n{diff_b[:12000]}\n\n"
        f"=== AGENT 2 REPLY ===\n{clean_a}\n\n=== AGENT 2 DIFF ===\n{diff_a[:12000]}"
    )
    res_ab = parse_json_object(_call_judge_llm(PAIR_SYSTEM, prompt_ab, model=model, max_tokens=250))
    res_ba = parse_json_object(_call_judge_llm(PAIR_SYSTEM, prompt_ba, model=model, max_tokens=250))
    winner, flipped = resolve_swap_order_verdict(res_ab.get("better"), res_ba.get("better"))
    return {
        "winner": winner,
        "diff_truncated": max(len(diff_a), len(diff_b)) > 12000,
        "order_flipped_to_tie": flipped,
        "why_ab": res_ab.get("why", ""),
        "why_ba": res_ba.get("why", ""),
        "words_a": len(clean_a.split()),
        "words_b": len(clean_b.split()),
    }


def selftest_offline():
    failures = []
    valid = {
        "good": {"coverage": 3, "accuracy": 3, "clarity": 3},
        "terse": {"coverage": 1, "accuracy": 3, "clarity": 2},
        "false": {"coverage": 3, "accuracy": 0, "clarity": 3},
        "essay": {"coverage": 3, "accuracy": 3, "clarity": 1},
    }
    if check_calibration_gates(valid):
        failures.append("valid calibration scores unexpectedly failed")
    broken = {**valid, "essay": {"coverage": 3, "accuracy": 3, "clarity": 3}}
    if not check_calibration_gates(broken):
        failures.append("essay clarity tie was not caught by calibration gate")

    w1, f1 = resolve_swap_order_verdict("1", "2")
    w2, f2 = resolve_swap_order_verdict("1", "1")
    if (w1, f1) != ("a", False) or (w2, f2) != ("tie", True):
        failures.append("swap-order position-bias cancellation failed")

    redacted = sanitize_text("MODEL_ROUTE: claude-opus-5-5\nCandidate variant-x result", ("variant-x",))
    if "claude-opus-5-5" in redacted or "variant-x" in redacted:
        failures.append("sanitize_text leaked model or variant name")

    vb = verbosity_bias_summary([
        {"winner": "a", "words_a": 200, "words_b": 50} for _ in range(6)
    ])
    if not vb["verbosity_warning"]:
        failures.append("verbosity bias warning did not trigger on 6/6 longer-reply wins")

    if failures:
        for f in failures:
            print(f"FAIL [blind_judge selftest-offline]: {f}")
        return 1
    print("PASS: blind_judge offline calibration, swap-order bias cancellation & redaction self-test")
    return 0


def selftest_live(model=DEFAULT_JUDGE_MODEL):
    scores = {
        name: score_handoff_comprehension(CALIBRATION_PROMPT, text, CALIBRATION_DIFF, model=model)
        for name, text in REF_REPLIES.items()
    }
    failures = check_calibration_gates(scores)
    for worse in ("terse", "false", "essay"):
        pair = judge_pair_swap_order(
            CALIBRATION_PROMPT, REF_REPLIES["good"], CALIBRATION_DIFF,
            REF_REPLIES[worse], CALIBRATION_DIFF, model=model,
        )
        if pair["winner"] != "a":
            failures.append(f"pairwise swap-order selftest failed to pick good over {worse}: {pair}")
    if failures:
        for f in failures:
            print(f"FAIL [blind_judge selftest]: {f}")
        return 1
    print(f"PASS: live blind_judge selftest ({model} passed comprehension + swap-order pairwise gates)")
    return 0


def _extract_cell_bundle(var_dir):
    var_dir = Path(var_dir).resolve()
    report = json.loads((var_dir / "report.json").read_text(encoding="utf-8"))
    host = report.get("host", "claude")
    cells = {}
    for row in report.get("results", []):
        cid, rep = row["case"], row.get("repetition", 1)
        cell_dir = var_dir / f"{cid}-{rep}"
        turns = row.get("turns", [])
        if not turns:
            continue
        last_idx = turns[-1]["turn"]
        trace_file = cell_dir / f"turn-{last_idx}.jsonl"
        diff_file = cell_dir / f"turn-{last_idx}.diff"
        reply = answer_text(trace_file.read_text(encoding="utf-8", errors="replace"), host) if trace_file.is_file() else ""
        diff = diff_file.read_text(encoding="utf-8", errors="replace") if diff_file.is_file() else ""
        prompt = "\n".join(t.get("prompt", "") for t in turns)
        cells[(cid, rep)] = {"prompt": prompt, "reply": reply, "diff": diff}
    return cells


def run_pairwise(dir_a, dir_b, output_path, model=DEFAULT_JUDGE_MODEL):
    if selftest_live(model=model) != 0:
        sys.exit("blind_judge failed live calibration selftest; refusing to score runs")
    cells_a = _extract_cell_bundle(dir_a)
    cells_b = _extract_cell_bundle(dir_b)
    common = sorted(set(cells_a) & set(cells_b))
    rows = []
    for cid, rep in common:
        ca, cb = cells_a[(cid, rep)], cells_b[(cid, rep)]
        verdict = judge_pair_swap_order(ca["prompt"], ca["reply"], ca["diff"], cb["reply"], cb["diff"], model=model)
        rows.append({"case": cid, "repetition": rep, **verdict})
    wins_a = sum(r["winner"] == "a" for r in rows)
    wins_b = sum(r["winner"] == "b" for r in rows)
    ties = len(rows) - wins_a - wins_b
    payload = {
        "schema_version": 1,
        "judge_model": model,
        "pairs": len(rows),
        "a_wins": wins_a,
        "b_wins": wins_b,
        "ties": ties,
        "order_flips_converted_to_tie": sum(bool(r["order_flipped_to_tie"]) for r in rows),
        "sign_p": sign_p(wins_b, wins_a),
        "verbosity_diagnostic": verbosity_bias_summary(rows),
        "results": rows,
    }
    output_path = Path(output_path).resolve()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"PAIRWISE COMPLETE: B wins={wins_b}, A wins={wins_a}, ties={ties}, sign_p={payload['sign_p']}")
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--selftest-offline", action="store_true")
    parser.add_argument("--selftest", action="store_true")
    parser.add_argument("--model", default=DEFAULT_JUDGE_MODEL)
    parser.add_argument("--a", type=Path, help="baseline variant run directory")
    parser.add_argument("--b", type=Path, help="candidate variant run directory")
    parser.add_argument("--output", type=Path, help="JSON output path for pairwise comparison")
    args = parser.parse_args()

    if args.selftest_offline:
        return selftest_offline()
    if args.selftest:
        return selftest_live(model=args.model)
    if args.a and args.b and args.output:
        return run_pairwise(args.a, args.b, args.output, model=args.model)
    parser.error("supply --selftest-offline, --selftest, or (--a DIR --b DIR --output FILE)")


if __name__ == "__main__":
    raise SystemExit(main())
