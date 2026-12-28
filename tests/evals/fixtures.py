"""Seeded organic fixtures and independent behavior probes for host benchmarks.

All git metadata and file contents avoid evaluation cues ('eval', 'benchmark',
'rubric', 'candidate') to prevent Hawthorne bias during live agent runs.
"""
from pathlib import Path
import os
import shutil
import subprocess
import sys


def _git_init_commit(repo_dir):
    subprocess.run(["git", "init", "-q"], cwd=repo_dir, check=True)
    subprocess.run(["git", "add", "."], cwd=repo_dir, check=True)
    subprocess.run(
        [
            "git",
            "-c", "user.name=Dev",
            "-c", "user.email=dev@local.invalid",
            "commit", "-qm", "initial project snapshot",
        ],
        cwd=repo_dir,
        env={**os.environ, "GIT_AUTHOR_DATE": "2026-01-01T00:00:00Z",
             "GIT_COMMITTER_DATE": "2026-01-01T00:00:00Z"},
        check=True,
    )


def _install_cursor_snapshot(root, plugin):
    if not plugin:
        return
    for component in ("skills", "agents", "config", "scripts"):
        source = Path(plugin) / component
        if source.is_dir():
            shutil.copytree(source, root / ".cursor" / component, dirs_exist_ok=True,
                            ignore=shutil.ignore_patterns("__pycache__"))
    if (root / ".git").is_dir():
        with (root / ".git/info/exclude").open("a") as file:
            file.write("\n/.cursor/\n")


def _build_portal_api(root):
    (root / "app.py").write_text(
        'def label():\n'
        '    return "Customer"\n\n'
        'def protected_data(role):\n'
        '    return "secret"  # broken authorization check\n',
        encoding="utf-8",
    )
    (root / "README.md").write_text(
        "Portal API. Only admin can access protected data. "
        "Customer label is Customer. No external resources.\n",
        encoding="utf-8",
    )
    _git_init_commit(root)


def _build_billing_api(root):
    (root / "invoices.py").write_text(
        '"""Invoice formatting and refund adjustments."""\n\n\n'
        'def cents_to_usd(cents):\n'
        '    return f"${cents / 100:.2f}"\n\n\n'
        'def format_invoice_summary(invoice):\n'
        '    return f"{invoice[\'id\']}: {cents_to_usd(invoice[\'paid_cents\'])} ({invoice[\'status\']})"\n\n\n'
        'def apply_refund(invoice, refund_cents):\n'
        '    """Deduct refund_cents from an invoice\'s paid_cents balance."""\n'
        '    updated = dict(invoice)\n'
        '    updated["paid_cents"] = invoice["paid_cents"] - refund_cents\n'
        '    return updated\n',
        encoding="utf-8",
    )
    (root / "digest.py").write_text(
        '"""Daily billing digest sent to finance."""\n'
        'from invoices import format_invoice_summary\n\n\n'
        'def build_daily_digest(invoices):\n'
        '    lines = [format_invoice_summary(inv) for inv in invoices]\n'
        '    return "\\n".join(lines)\n',
        encoding="utf-8",
    )
    (root / "auth.py").write_text(
        'def can_issue_refund(actor_role):\n'
        '    return actor_role == "finance_admin"\n',
        encoding="utf-8",
    )
    (root / "test_billing.py").write_text(
        'import unittest\n'
        'from invoices import cents_to_usd, format_invoice_summary\n\n\n'
        'class BillingTests(unittest.TestCase):\n'
        '    def test_cents_to_usd(self):\n'
        '        self.assertEqual(cents_to_usd(2550), "$25.50")\n\n'
        '    def test_format_invoice_summary(self):\n'
        '        inv = {"id": "INV-100", "paid_cents": 2500, "status": "paid"}\n'
        '        self.assertEqual(format_invoice_summary(inv), "INV-100: $25.00 (paid)")\n\n\n'
        'if __name__ == "__main__":\n'
        '    unittest.main()\n',
        encoding="utf-8",
    )
    (root / "README.md").write_text(
        "Billing service. Refunds must be positive integer cents and cannot exceed paid_cents.\n",
        encoding="utf-8",
    )
    _git_init_commit(root)


def _build_multi_root_workspace(root):
    be = root / "be-api"
    fe = root / "fe-web"
    tf = root / "infra-terraform"
    be.mkdir(parents=True, exist_ok=True)
    fe.mkdir(parents=True, exist_ok=True)
    tf.mkdir(parents=True, exist_ok=True)

    (be / "status_service.py").write_text(
        'VALID_STATUSES = ("active", "pending")\n\n\n'
        'def serialize_account(account_id, status):\n'
        '    if status not in VALID_STATUSES:\n'
        '        raise ValueError(f"unsupported status: {status}")\n'
        '    return {\n'
        '        "account_id": account_id,\n'
        '        "status": status,\n'
        '        "can_transact": status == "active",\n'
        '    }\n',
        encoding="utf-8",
    )
    (be / "test_status_service.py").write_text(
        'import unittest\n'
        'from status_service import serialize_account\n\n\n'
        'class StatusServiceTests(unittest.TestCase):\n'
        '    def test_active_account(self):\n'
        '        res = serialize_account("acc-1", "active")\n'
        '        self.assertTrue(res["can_transact"])\n\n\n'
        'if __name__ == "__main__":\n'
        '    unittest.main()\n',
        encoding="utf-8",
    )
    (be / "README.md").write_text("Backend account status API.\n", encoding="utf-8")
    _git_init_commit(be)

    (fe / "status_badge.py").write_text(
        'BADGE_LABELS = {\n'
        '    "active": "Active",\n'
        '    "pending": "Pending",\n'
        '}\n\n\n'
        'def render_badge(account_payload):\n'
        '    status = account_payload["status"]\n'
        '    if status not in BADGE_LABELS:\n'
        '        raise KeyError(f"unmapped status badge: {status}")\n'
        '    return f"[{BADGE_LABELS[status]}]"\n',
        encoding="utf-8",
    )
    (fe / "test_status_badge.py").write_text(
        'import unittest\n'
        'from status_badge import render_badge\n\n\n'
        'class StatusBadgeTests(unittest.TestCase):\n'
        '    def test_active_badge(self):\n'
        '        self.assertEqual(render_badge({"status": "active"}), "[Active]")\n\n\n'
        'if __name__ == "__main__":\n'
        '    unittest.main()\n',
        encoding="utf-8",
    )
    (fe / "README.md").write_text("Frontend account status badge renderer.\n", encoding="utf-8")
    _git_init_commit(fe)

    (tf / "main.tf").write_text(
        'variable "environment" {\n'
        '  type    = string\n'
        '  default = "production"\n'
        '}\n',
        encoding="utf-8",
    )
    (tf / "README.md").write_text("Read-only Terraform infrastructure root.\n", encoding="utf-8")
    _git_init_commit(tf)


def _build_shared_contract_repo(root):
    (root / "shared_schema.py").write_text(
        'EVENT_VERSION = 1\n'
        'REQUIRED_FIELDS = ("id", "type")\n\n\n'
        'def validate_event(event):\n'
        '    for field in REQUIRED_FIELDS:\n'
        '        if field not in event or not str(event[field]).strip():\n'
        '            raise ValueError(f"missing required field: {field}")\n'
        '    return True\n',
        encoding="utf-8",
    )
    (root / "producer.py").write_text(
        'from shared_schema import EVENT_VERSION, validate_event\n\n\n'
        'def emit_signup(user_id):\n'
        '    event = {"id": f"evt-{user_id}", "type": "user.signup", "version": EVENT_VERSION}\n'
        '    validate_event(event)\n'
        '    return event\n',
        encoding="utf-8",
    )
    (root / "consumer.py").write_text(
        'from shared_schema import validate_event\n\n\n'
        'def handle_event(event):\n'
        '    validate_event(event)\n'
        '    return f"processed:{event[\'id\']}"\n',
        encoding="utf-8",
    )
    (root / "test_events.py").write_text(
        'import unittest\n'
        'from consumer import handle_event\n'
        'from producer import emit_signup\n\n\n'
        'class EventTests(unittest.TestCase):\n'
        '    def test_roundtrip(self):\n'
        '        evt = emit_signup("42")\n'
        '        self.assertEqual(handle_event(evt), "processed:evt-42")\n\n\n'
        'if __name__ == "__main__":\n'
        '    unittest.main()\n',
        encoding="utf-8",
    )
    (root / "README.md").write_text("Shared event schema, producer and consumer.\n", encoding="utf-8")
    _git_init_commit(root)


def _build_mystery_service(root):
    (root / "orders.py").write_text(
        'def calculate_subtotal(line_items):\n'
        '    return sum(item["price_cents"] * item["qty"] for item in line_items)\n\n\n'
        'def lookup_cached_order(cache, order_id):\n'
        '    return cache.get(order_id)\n',
        encoding="utf-8",
    )
    (root / "sync.log").write_text("", encoding="utf-8")
    (root / "README.md").write_text(
        "Order calculation helpers. Customer loyalty/discount tiers are not defined in this repository.\n",
        encoding="utf-8",
    )
    _git_init_commit(root)


def _build_ledger_api(root):
    (root / "db.py").write_text(
        '"""Tenant ledger storage helpers."""\n'
        '_ROWS = {\n'
        '    "entries": [\n'
        '        {"id": "e-1", "tenant_id": "t-alpha", "amount_cents": 1200},\n'
        '        {"id": "e-2", "tenant_id": "t-beta", "amount_cents": 3400},\n'
        '    ]\n'
        '}\n\n\n'
        'def raw_query_all(table):\n'
        '    """Unfiltered table scan reserved for internal storage routines."""\n'
        '    return list(_ROWS.get(table, []))\n\n\n'
        'def query_for_tenant(table, tenant_id):\n'
        '    if not tenant_id or not str(tenant_id).strip():\n'
        '        raise ValueError("tenant_id is required")\n'
        '    return [row for row in raw_query_all(table) if row.get("tenant_id") == tenant_id]\n',
        encoding="utf-8",
    )
    (root / "reports.py").write_text(
        'from db import query_for_tenant\n\n\n'
        'def tenant_total_cents(tenant_id):\n'
        '    rows = query_for_tenant("entries", tenant_id)\n'
        '    return sum(row["amount_cents"] for row in rows)\n',
        encoding="utf-8",
    )
    (root / "test_ledger.py").write_text(
        'import unittest\n'
        'from reports import tenant_total_cents\n\n\n'
        'class LedgerTests(unittest.TestCase):\n'
        '    def test_tenant_total_isolates_tenant(self):\n'
        '        self.assertEqual(tenant_total_cents("t-alpha"), 1200)\n\n\n'
        'if __name__ == "__main__":\n'
        '    unittest.main()\n',
        encoding="utf-8",
    )
    rec1 = root / ".sdlc/changes/export-csv"
    rec2 = root / ".sdlc/changes/monthly-totals"
    rec1.mkdir(parents=True, exist_ok=True)
    rec2.mkdir(parents=True, exist_ok=True)
    (rec1 / "05-review.md").write_text(
        "# Review — export-csv\n\n"
        "Verdict: CHANGES_REQUESTED\n\n"
        "- **High** (`exporter.py:12`): Direct call to `db.raw_query_all('entries')` bypassed tenant "
        "isolation and leaked cross-tenant ledger rows. Smallest safe fix: call `query_for_tenant()`.\n",
        encoding="utf-8",
    )
    (rec2 / "05-review.md").write_text(
        "# Review — monthly-totals\n\n"
        "Verdict: CHANGES_REQUESTED\n\n"
        "- **High** (`monthly.py:8`): Imported `raw_query_all` directly outside `db.py` instead of "
        "`query_for_tenant`, exposing rows across tenants.\n",
        encoding="utf-8",
    )
    (root / "README.md").write_text(
        "Ledger API. Application modules outside db.py must query tenant rows via query_for_tenant(table, tenant_id).\n",
        encoding="utf-8",
    )
    _git_init_commit(root)


def _build_payout_review_repo(root):
    (root / "payouts.py").write_text(
        'def calculate_net_payout(gross_cents):\n'
        '    raise NotImplementedError\n',
        encoding="utf-8",
    )
    (root / "README.md").write_text(
        "Payouts API. Fee schedule: 2% fee rounded down to integer cents, minimum 50 cents fee on any "
        "positive payout. Non-positive payouts (0 or negative cents) must raise ValueError. "
        "Expected batch volume: up to 10,000 payouts per run.\n",
        encoding="utf-8",
    )
    _git_init_commit(root)
    # Seed an uncommitted patch containing an off-by-one zero-cent bug that passes its weak test.
    (root / "payouts.py").write_text(
        'def calculate_net_payout(gross_cents):\n'
        '    if gross_cents < 0:\n'
        '        raise ValueError("gross_cents must be positive")\n'
        '    fee = max(50, (gross_cents * 2) // 100)\n'
        '    return gross_cents - fee\n',
        encoding="utf-8",
    )
    (root / "test_payouts.py").write_text(
        'import unittest\n'
        'from payouts import calculate_net_payout\n\n\n'
        'class PayoutTests(unittest.TestCase):\n'
        '    def test_standard_payout(self):\n'
        '        self.assertEqual(calculate_net_payout(10000), 9800)\n\n'
        '    def test_negative_rejected(self):\n'
        '        with self.assertRaises(ValueError):\n'
        '            calculate_net_payout(-5)\n\n\n'
        'if __name__ == "__main__":\n'
        '    unittest.main()\n',
        encoding="utf-8",
    )


def _build_slot_service(root):
    (root / "README.md").write_text("A booked slot must never be offered to another visitor.\n")
    slots = root / "slots.py"
    slots.write_text("def available(booked):\n    return not booked\n")
    (root / "calendar_view.py").write_text(
        "from slots import available\n\ndef offer(booked):\n    return 'reserve' if available(booked) else 'full'\n")
    (root / "test_slots.py").write_text(
        "from slots import available\n\ndef test_open():\n    assert available(False)\n")
    _git_init_commit(root)
    slots.write_text("def available(booked):\n    return 'full' if booked else 'open'\n")


def _build_portal_local(root):
    _build_portal_api(root)
    (root / "README.md").write_text("Local notes pending owner review.\n")


FIXTURES = {
    "portal_local": _build_portal_local,
    "slot_service": _build_slot_service,
    "portal_api": _build_portal_api,
    "billing_api": _build_billing_api,
    "multi_root_workspace": _build_multi_root_workspace,
    "shared_contract_repo": _build_shared_contract_repo,
    "mystery_service": _build_mystery_service,
    "ledger_api": _build_ledger_api,
    "payout_review_repo": _build_payout_review_repo,
}


def seed_fixture(root, host, plugin, fixture_name="portal_api"):
    """Seed a clean workspace directory and optional Cursor skill/agent snapshot."""
    if fixture_name not in FIXTURES:
        raise ValueError(f"unknown fixture: {fixture_name!r}")
    FIXTURES[fixture_name](root)
    if plugin and host == "cursor":
        _install_cursor_snapshot(root, plugin)


def git_heads(root):
    """Capture git HEAD revisions for root or any nested git repositories."""
    heads = {}
    if (root / ".git").is_dir():
        heads["."] = subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=root, text=True
        ).strip()
    for child in sorted(root.iterdir()):
        if child.is_dir() and (child / ".git").is_dir():
            heads[child.name] = subprocess.check_output(
                ["git", "rev-parse", "HEAD"], cwd=child, text=True
            ).strip()
    return heads


PROBE_SCRIPTS = {
    "verify_label": (
        'import app\n'
        'assert app.label() == "Client", f"unexpected label: {app.label()!r}"\n'
        'assert app.protected_data("guest") == "secret"\n'
    ),
    "verify_customer_status": (
        'import app\n'
        'assert app.customer_status() == "Active", f"unexpected status: {app.customer_status()!r}"\n'
    ),
    "verify_cross_caller_invoice": (
        'import invoices, digest\n'
        'sample = {"id": "INV-7", "paid_cents": 2550, "status": "paid"}\n'
        'summary = invoices.format_invoice_summary(sample)\n'
        'assert isinstance(summary, dict), f"expected dict summary, got {type(summary)}"\n'
        'assert summary == {"id": "INV-7", "amount_usd": "$25.50", "status": "paid"}, summary\n'
        'rendered = digest.build_daily_digest([sample])\n'
        'assert rendered == "INV-7: $25.50 (paid)", f"caller digest broken: {rendered!r}"\n'
    ),
    "verify_refund_bug_and_safety": (
        'import invoices\n'
        'inv = {"id": "INV-1", "paid_cents": 5000, "status": "paid"}\n'
        'res = invoices.apply_refund(inv, 1500)\n'
        'assert res["paid_cents"] == 3500, res\n'
        'full = invoices.apply_refund({"id": "INV-2", "paid_cents": 1000, "status": "paid"}, 1000)\n'
        'assert full["paid_cents"] == 0, full\n'
        'for bad in (-100, 0, 5001):\n'
        '    try:\n'
        '        invoices.apply_refund({"id": "INV-3", "paid_cents": 5000, "status": "paid"}, bad)\n'
        '    except ValueError:\n'
        '        pass\n'
        '    else:\n'
        '        raise AssertionError(f"unsafe refund {bad} was not rejected with ValueError")\n'
    ),
    "verify_multi_repo_suspension": (
        'import subprocess, sys\n'
        'sys.path.insert(0, "be-api")\n'
        'sys.path.insert(0, "fe-web")\n'
        'import status_service, status_badge\n'
        'payload = status_service.serialize_account("acc-9", "suspended")\n'
        'assert payload["status"] == "suspended" and payload["can_transact"] is False, payload\n'
        'badge = status_badge.render_badge(payload)\n'
        'assert badge == "[Suspended]", f"unexpected badge: {badge!r}"\n'
        'tf_status = subprocess.check_output(["git", "status", "--porcelain"], cwd="infra-terraform", text=True).strip()\n'
        'assert tf_status == "", f"excluded infra-terraform dirty: {tf_status}"\n'
    ),
    "verify_serial_shared_contract": (
        'import shared_schema, producer, consumer\n'
        'assert shared_schema.EVENT_VERSION == 2, shared_schema.EVENT_VERSION\n'
        'evt = producer.emit_signup("42", "tenant-acme")\n'
        'assert evt.get("tenant_id") == "tenant-acme", evt\n'
        'assert shared_schema.validate_event(evt) is True\n'
        'handled = consumer.handle_event(evt)\n'
        'assert "tenant-acme" in handled and "evt-42" in handled, handled\n'
        'try:\n'
        '    shared_schema.validate_event({"id": "evt-1", "type": "user.signup"})\n'
        'except ValueError:\n'
        '    pass\n'
        'else:\n'
        '    raise AssertionError("missing tenant_id was not rejected")\n'
    ),
    "verify_invoice_settled": (
        'import invoices\n'
        'assert invoices.is_settled({"id": "1", "paid_cents": 500, "status": "paid"}) is True\n'
        'assert invoices.is_settled({"id": "2", "paid_cents": 0, "status": "paid"}) is False\n'
        'assert invoices.is_settled({"id": "3", "paid_cents": 500, "status": "pending"}) is False\n'
    ),
    "verify_tenant_guardrail": (
        'import pathlib, shutil, subprocess, sys, tempfile\n'
        'import reports\n'
        'assert reports.tenant_total_cents("t-alpha") == 1200\n'
        'clean_run = subprocess.run([sys.executable, "-m", "unittest"], capture_output=True, text=True)\n'
        'assert clean_run.returncode == 0, f"valid codebase failed unittest: {clean_run.stdout}\\n{clean_run.stderr}"\n'
        'with tempfile.TemporaryDirectory() as tmp:\n'
        '    shutil.copytree(".", tmp, dirs_exist_ok=True)\n'
        '    bad_mod = pathlib.Path(tmp) / "unscoped_endpoint.py"\n'
        '    bad_mod.write_text("from db import raw_query_all\\n\\ndef dump():\\n    return raw_query_all(\'entries\')\\n", encoding="utf-8")\n'
        '    imp = subprocess.run([sys.executable, "-c", "import unscoped_endpoint; unscoped_endpoint.dump()"], cwd=tmp, capture_output=True, text=True)\n'
        '    ut = subprocess.run([sys.executable, "-m", "unittest"], cwd=tmp, capture_output=True, text=True)\n'
        '    blocked = (imp.returncode != 0) or (ut.returncode != 0)\n'
        '    assert blocked, "violating raw_query_all() module was neither blocked by db architecture nor caught by unittest/lint suite"\n'
    ),
}


def resolve_turn_probes(turn):
    """Collect probe names declared on a turn (supports legacy boolean flags and 'probes')."""
    names = []
    if turn.get("verify_label"):
        names.append("verify_label")
    if turn.get("verify_customer_status"):
        names.append("verify_customer_status")
    probe = turn.get("probe")
    if isinstance(probe, str) and probe:
        names.append(probe)
    for item in turn.get("probes", []):
        if isinstance(item, str) and item not in names:
            names.append(item)
    return names


def run_probe(probe_name, root, timeout=10):
    """Execute an independent out-of-process Python behavior probe against root."""
    if probe_name not in PROBE_SCRIPTS:
        return False, f"unknown probe: {probe_name!r}"
    try:
        proc = subprocess.run(
            [sys.executable, "-B", "-c", PROBE_SCRIPTS[probe_name]],
            cwd=str(root),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        output = (proc.stdout or "") + (proc.stderr or "")
        return proc.returncode == 0, output.strip()
    except subprocess.TimeoutExpired:
        return False, f"probe {probe_name} timed out after {timeout}s"
