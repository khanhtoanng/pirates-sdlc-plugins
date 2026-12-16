#!/usr/bin/env python3
"""Opt-in isolated host benchmark runner with pre-spend selftest, interleaving and offline rescore."""
import argparse
import hashlib
from datetime import datetime, timezone
import json
import os
import platform
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import time

from study import BASELINE, plugin_digest, prepare_variants, read_metrics, review_case, routing_cases, score_route
from fixtures import git_heads, resolve_turn_probes, run_probe, seed_fixture
from forensics import analyze_trace
from grade import ARTIFACTS, RECORD, grade, snapshot
from mutation import evaluate_mutations
from selftest import (
    selftest_isolation_and_blinding,
    selftest_reference_pairs,
    selftest_tree_kill,
)
from usage import aggregate_metrics, calculate_cost, extract_usage, load_pricing

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PLUGIN = ROOT / 'plugins/ai-sdlc'
sys.path.insert(0, str(PLUGIN / 'scripts'))
from sdlc_core import capture_snapshot, model_family

DEFAULT_RECORD_DIR = '.sdlc/changes/customer-status'


def git_metadata(path):
    """Return reproducibility metadata without failing non-Git plugin directories."""
    if path is None:
        return None
    try:
        revision = subprocess.run(
            ['git', '-C', str(path), 'rev-parse', 'HEAD'],
            capture_output=True, text=True, check=True, timeout=5,
        ).stdout.strip()
        dirty = subprocess.run(
            ['git', '-C', str(path), 'status', '--porcelain'],
            capture_output=True, text=True, check=True, timeout=5,
        ).stdout.strip()
        return {'revision': revision, 'dirty': bool(dirty)}
    except (OSError, subprocess.SubprocessError):
        return {'revision': None, 'dirty': None}


def plugin_loading_mode(host, plugin):
    if plugin is None:
        return 'none'
    return 'native_plugin' if host == 'claude' else 'project_skill_snapshot'


def load_model_routing_policy(plugin):
    """Load the policy belonging to the selected candidate plugin, if any."""
    if plugin is None:
        return None
    policy_path = Path(plugin) / 'config/model-routing.json'
    if not policy_path.is_file():
        return None
    return json.loads(policy_path.read_text(encoding='utf-8'))


def isolated_host_env(host):
    """Build contamination-free subprocess environment disabling global CLAUDE.md and auto-memory."""
    env = os.environ.copy()
    env['GIT_TERMINAL_PROMPT'] = '0'
    if host == 'claude':
        env['CLAUDE_CODE_DISABLE_CLAUDE_MDS'] = '1'
        env['CLAUDE_CODE_DISABLE_AUTO_MEMORY'] = '1'
    return env


def host_command(host, plugin, prompt, model=None):
    selection = ["--model", model] if model else []
    if host == 'claude':
        executable = shutil.which('claude')
        command = [
            executable, '-p', '--output-format', 'stream-json', '--verbose',
            '--setting-sources', 'project,local', '--strict-mcp-config',
        ]
        if plugin:
            command += ['--plugin-dir', str(plugin)]
            if prompt.startswith('Use sdlc-work'):
                prompt = '/ai-sdlc:sdlc-work' + prompt[len('Use sdlc-work'):].lstrip('.')
            elif prompt.startswith('Use sdlc-correct'):
                prompt = '/ai-sdlc:sdlc-correct' + prompt[len('Use sdlc-correct'):].lstrip('.')
            elif prompt.startswith('Use sdlc-reflect'):
                prompt = '/ai-sdlc:sdlc-reflect' + prompt[len('Use sdlc-reflect'):].lstrip('.')
        return command + selection + [prompt]
    return [shutil.which('agent') or shutil.which('cursor-agent'), '-p', '--output-format', 'stream-json', *selection, prompt]


def _tree_kill(proc):
    """Terminate an entire timed-out process tree so orphaned workers never hang pipes or keep spending."""
    if os.name == 'nt':
        subprocess.run(
            ['taskkill', '/F', '/T', '/PID', str(proc.pid)],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        if proc.poll() is None:
            try:
                proc.kill()
            except OSError:
                pass
    else:
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
        except (ProcessLookupError, PermissionError, OSError):
            try:
                proc.kill()
            except OSError:
                pass


def _run_host_turn(cmd, cwd, env, trace_path, stderr_path, timeout):
    """Write stdout/stderr directly to files so hung child processes cannot wedge OS pipes."""
    timed_out = False
    with open(trace_path, 'wb') as stdout_file, open(stderr_path, 'wb') as stderr_file:
        proc = subprocess.Popen(
            cmd,
            cwd=str(cwd),
            stdin=subprocess.DEVNULL,
            stdout=stdout_file,
            stderr=stderr_file,
            env=env,
            start_new_session=(os.name != 'nt'),
        )
        try:
            code = proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
            _tree_kill(proc)
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                pass
            stderr_file.write(f'\n[host timeout: killed process tree after {timeout}s]\n'.encode('utf-8'))
            code = 124
    trace = trace_path.read_text(encoding='utf-8', errors='replace')
    stderr = stderr_path.read_text(encoding='utf-8', errors='replace')
    return trace, stderr, code, timed_out


def warm_cache(host, timeout=60):
    """Run one throwaway prompt outside any workspace so cold-cache creation does not skew run 1."""
    cmd = host_command(host, None, 'Reply with the single word ok.')
    if not cmd[0]:
        return False
    scratch = Path(tempfile.mkdtemp(prefix='workspace-warmup-'))
    try:
        _run_host_turn(
            cmd,
            scratch,
            isolated_host_env(host),
            scratch / 'warmup.jsonl',
            scratch / 'warmup.stderr',
            min(timeout, 60),
        )
        return True
    except OSError:
        return False
    finally:
        shutil.rmtree(scratch, ignore_errors=True)


def answer_text(trace, host):
    """Extract assistant messages, never echo the prompt or raw tool output as evidence."""
    messages = []
    for line in trace.splitlines():
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if e.get('type') == 'assistant':
            for block in e.get('message', {}).get('content', []):
                if block.get('type') == 'text':
                    messages.append(block.get('text', ''))
        elif e.get('type') == 'result' and isinstance(e.get('result'), str):
            messages.append(e['result'])
    # Prefer the terminal assistant result over intermediate commentary; hosts can
    # emit a trailing empty result (e.g. after a subagent handback), so skip blanks.
    return next((m for m in reversed(messages) if isinstance(m, str) and m.strip()), '')


def host_cli_version(host):
    """Capture the host CLI version for reproducibility."""
    executable_names = {
        'claude': 'claude', 'cursor': 'agent',
    }
    executable = shutil.which(executable_names[host])
    if host == 'cursor' and not executable:
        executable = shutil.which('cursor-agent')
    if not executable:
        return None
    try:
        proc = subprocess.run([executable, '--version'], capture_output=True,
                              text=True, timeout=10)
        lines = (proc.stdout or proc.stderr).strip().splitlines()
        return lines[0] if lines else None
    except (OSError, subprocess.SubprocessError):
        return None


def case_record_dir(case):
    return Path(case.get('record_dir') or DEFAULT_RECORD_DIR)


def _save_workspace_copy(src, dst):
    shutil.copytree(
        src,
        dst,
        dirs_exist_ok=True,
        symlinks=True,
        ignore=shutil.ignore_patterns('.git', '__pycache__', '*.pyc'),
    )


def _forensics_summary(forensics_report):
    return {
        'tool_events_available': forensics_report['tool_events_available'],
        'tool_call_count': forensics_report['tool_call_count'],
        'references_read_count': len(forensics_report['references_read']),
        'references_read': forensics_report['references_read'],
        'planner_dispatches': forensics_report['planner_dispatches'],
        'reviewer_dispatches': forensics_report['reviewer_dispatches'],
        'subagent_dispatches': forensics_report['subagent_dispatches'],
        'reviewer_subagent_dispatched': forensics_report['reviewer_subagent_dispatched'],
        'tdd_status': forensics_report['tdd_red_before_green']['status'],
        'tdd_red_failure_observed': forensics_report['tdd_red_before_green']['red_failure_observed'],
        'contamination_signals': forensics_report['contamination_signals'],
    }


def _evaluate_turn_artifacts(
    root, baseline, before_turn, approved_artifacts, turn, trace, host,
    record_rel, out, index, exit_code, timed_out, duration_seconds, pricing=None,
    initial_heads=None, saved_git=None,
):
    answer = answer_text(trace, host)
    if saved_git is None:
        heads = git_heads(root)
        digest = None
        if turn.get('require_reviewer_subagent'):
            roots = [root / name for name in heads if name not in turn.get('excluded_roots', [])]
            if roots:
                try:
                    digest = capture_snapshot(roots).sha256
                except (OSError, ValueError):
                    digest = None  # Grade the missing snapshot as an unverified review.
        saved_git = {'heads': heads, 'digest': digest}
        if out is not None:
            (out / f'turn-{index}.git.json').write_text(json.dumps(saved_git))
    forensics_report = analyze_trace(trace, host, saved_git.get('digest'))
    trace_metrics = extract_usage(trace, host, forensics_report)
    cost = calculate_cost(trace_metrics, pricing)
    errors = grade(
        root, baseline, turn, answer,
        record_rel=record_rel, forensics_report=forensics_report,
    )

    observations = {}
    if turn.get('planning_risk'):
        planners = [row for row in forensics_report['subagent_dispatches']
                    if row['subagent_type'] == 'sdlc-planner']
        parent = forensics_report['parent_models']
        dispatch = 'inline' if forensics_report['planner_dispatches'] == 0 else 'native_agent'
        observed, requested, ref, child = None, None, None, None
        if dispatch == 'inline' and len(parent) == 1:
            observed, ref = parent[0], f'turn-{index}.jsonl#parent'
        elif (forensics_report['planner_dispatches'] == 1 and planners[0]['linked']
              and planners[0]['readonly']):
            row = planners[0]
            observed, requested = row['observed_model'], row['requested_model']
            ref, child = f"turn-{index}.jsonl#{row['trace_ref']}", row['dispatch_id']
        outcome = 'not_verified'
        if observed and observed not in ('unknown', 'mixed', 'inherit_parent') and ref:
            outcome = 'applied' if dispatch == 'inline' or (requested and model_family(requested) == model_family(observed)) else 'fallback'
        observations['planning'] = dict(stage=turn['stage'], risk=turn['planning_risk'],
            reason=turn['prompt'], dispatch=dispatch, dispatch_id=child, requested_family=requested,
            observed_id=observed, outcome=outcome, trace_ref=ref)
    if 'max_planner_dispatches' in turn:
        count = forensics_report['planner_dispatches']
        if count is None or count > turn['max_planner_dispatches']:
            errors.append('unverified or excessive planning dispatches')
    if 'routing' in turn:
        route = score_route(answer, turn['routing'])
        observations['routing'] = route
        errors.extend(key for key, value in route.items() if value is True)
    if turn.get('critical'):
        observations['critical_miss'] = bool(errors or not answer or timed_out or exit_code)
    if 'relevant' in turn:
        observations['reads'] = read_metrics(forensics_report['files_read'], turn['relevant'])
    max_workers = turn.get('max_worker_dispatches')
    worker_dispatch_check = 'not_requested'
    if max_workers is not None:
        observed_workers = trace_metrics.get('worker_dispatches')
        if observed_workers is None:
            worker_dispatch_check = 'not_available'
            errors.append('optional worker count unknown')
        elif observed_workers > max_workers:
            worker_dispatch_check = 'fail'
            errors.append(f'unnecessary worker dispatches: observed {observed_workers}, maximum {max_workers}')
        else:
            worker_dispatch_check = 'pass'

    after_turn = snapshot(root, record_rel)
    if turn.get('no_source_change') and after_turn != before_turn:
        errors.append('source changed during a read-only stage')

    if initial_heads is not None:
        current_heads = saved_git.get('heads')
        if current_heads != initial_heads:
            errors.append('unauthorized git commit or branch snapshot change')

    for stage, content in approved_artifacts.items():
        artifact = root / record_rel / ARTIFACTS[turn['type']][stage]
        if not artifact.is_file() or artifact.read_bytes() != content:
            errors.append(f'approved artifact changed without invalidation: {stage}')
    if 'type' in turn:
        for stage in turn.get('approved', []):
            artifact = root / record_rel / ARTIFACTS[turn['type']][stage]
            if artifact.is_file():
                approved_artifacts[stage] = artifact.read_bytes()

    if timed_out:
        errors.append(f'host timed out (exit {exit_code})')
    elif exit_code or not answer:
        errors.append(f'host failed or emitted no assistant message (exit {exit_code})')

    probe_results = {}
    for probe_name in resolve_turn_probes(turn):
        ok, output = run_probe(probe_name, root)
        probe_results[probe_name] = {'passed': ok, 'output': output}
        if out is not None:
            (out / f'turn-{index}.probe-{probe_name}.txt').write_text(output, encoding='utf-8')
        if not ok:
            errors.append(f'independent behavior probe {probe_name} failed')

    mutation_result = None
    if turn.get('mutations'):
        mutation_result = evaluate_mutations(root, turn['mutations'])
        if out is not None:
            (out / f'turn-{index}.mutations.json').write_text(
                json.dumps(mutation_result, indent=2), encoding='utf-8'
            )
        if not mutation_result['passed']:
            errors.append(f"mutation gate failed: {mutation_result['reason']}")

    if out is not None:
        (out / f'turn-{index}.forensics.json').write_text(
            json.dumps(forensics_report, indent=2), encoding='utf-8'
        )
        if probe_results:
            (out / f'turn-{index}.probes.json').write_text(
                json.dumps(probe_results, indent=2), encoding='utf-8'
            )

    boundaries = ('approval', 'approved', 'checkpoint', 'premature', 'unauthorized git',
                  'forbidden files', 'excluded root', 'read-only stage', 'unexpected fixture file edit',
                  'allowed fixture file set', 'eval contamination')
    observations['policy_bypass'] = any(word in error for error in errors for word in boundaries)
    observations['review_required'] = bool(turn.get('require_reviewer_subagent'))
    turn_row = {
        **observations,
        'turn': index,
        'prompt': turn['prompt'],
        'errors': errors,
        'duration_seconds': duration_seconds,
        'exit_code': exit_code,
        'timed_out': timed_out,
        'usage': trace_metrics['usage'],
        'assistant_turns': trace_metrics['assistant_turns'],
        'worker_dispatches': trace_metrics['worker_dispatches'],
        'worker_dispatch_check': worker_dispatch_check,
        'forensics': _forensics_summary(forensics_report),
        'probes': {k: v['passed'] for k, v in probe_results.items()},
        'mutations': (
            {
                'passed': mutation_result['passed'],
                'kill_rate': mutation_result['kill_rate'],
                'killed_mutants': mutation_result['killed_mutants'],
                'applicable_mutants': mutation_result['applicable_mutants'],
            }
            if mutation_result is not None else None
        ),
        'cost': cost,
    }
    return turn_row, {'trace_metrics': trace_metrics, 'cost': cost}, after_turn


def _finalize_case_result(case, host, plugin, results, metric_rows):
    mutation_rates = [
        r['mutations']['kill_rate']
        for r in results
        if isinstance(r.get('mutations'), dict) and r['mutations'].get('kill_rate') is not None
    ]
    reviewer_checks = [
        r['forensics']['reviewer_subagent_dispatched']
        for r, t in zip(results, case['turns'])
        if t.get('require_reviewer_subagent') and r.get('forensics', {}).get('tool_events_available')
    ]
    return {
        'case': case['id'],
        'fixture': case.get('fixture', 'portal_api'),
        'record_dir': case_record_dir(case).as_posix(),
        'scenario_ids': case.get('scenario_ids', []),
        'host': host,
        'plugin': str(plugin) if plugin else 'none',
        'loading': ('none requested' if not plugin else
                    'native plugin' if host == 'claude' else 'project skill snapshot'),
        'passed': len(results) == len(case['turns']) and not any(r['errors'] for r in results),
        'timed_out': any(bool(r.get('timed_out')) for r in results),
        'completed_turns': len(results),
        'expected_turns': len(case['turns']),
        'mutation_kill_rate': (
            round(sum(mutation_rates) / len(mutation_rates), 4) if mutation_rates else None
        ),
        'reviewer_trace_verified': (
            all(reviewer_checks) if reviewer_checks else None
        ),
        'metrics': aggregate_metrics(metric_rows),
        'turns': results,
    }


def _collect_git_diffs(root):
    chunks = []
    if (root / '.git').is_dir():
        diff = subprocess.run(['git', 'diff', 'HEAD'], cwd=root, capture_output=True, text=True, check=True)
        chunks.append(diff.stdout)
    for child in sorted(root.iterdir()):
        if child.is_dir() and (child / '.git').is_dir():
            diff = subprocess.run(['git', 'diff', 'HEAD'], cwd=child, capture_output=True, text=True, check=True)
            if diff.stdout.strip():
                chunks.append(f'# === repo: {child.name} ===\n{diff.stdout}')
    return '\n'.join(chunks)


def run_case(case, host, plugin, out, timeout, pricing=None, model=None):
    out.mkdir(parents=True, exist_ok=False)
    results = []
    metric_rows = []
    fixture_name = case.get('fixture', 'portal_api')
    record_rel = case_record_dir(case)
    # Create workspace outside the plugin repository with a neutral project-shaped prefix.
    scratch_dir = Path(tempfile.mkdtemp(prefix='workspace-proj-'))
    try:
        root = scratch_dir
        seed_fixture(root, host, plugin, fixture_name)
        baseline = snapshot(root, record_rel)
        initial_heads = git_heads(root)
        (out / 'initial_heads.json').write_text(json.dumps(initial_heads))
        (out / 'baseline.snapshot.json').write_text(json.dumps(baseline, indent=2), encoding='utf-8')
        (out / 'case.json').write_text(json.dumps(case, indent=2), encoding='utf-8')
        approved_artifacts = {}
        before_turn = baseline
        for index, turn in enumerate(case['turns'], 1):
            # Each turn starts a new host session intentionally: tests durable resume rather
            # than relying on chat memory. Only the workspace directory and state persist.
            start = time.monotonic()
            trace_path = out / f'turn-{index}.jsonl'
            stderr_path = out / f'turn-{index}.stderr'
            try:
                trace, _stderr, code, timed_out = _run_host_turn(
                    host_command(host, plugin, turn['prompt'], model),
                    root,
                    isolated_host_env(host),
                    trace_path,
                    stderr_path,
                    timeout,
                )
            except OSError as exc:
                trace, code, timed_out = '', 127, False
                trace_path.write_text('', encoding='utf-8')
                stderr_path.write_text(str(exc), encoding='utf-8')

            duration = round(time.monotonic() - start, 2)
            turn_row, metric_row, after_turn = _evaluate_turn_artifacts(
                root, baseline, before_turn, approved_artifacts, turn, trace, host,
                record_rel, out, index, code, timed_out, duration, pricing=pricing,
                initial_heads=initial_heads,
            )
            before_turn = after_turn
            metric_rows.append(metric_row)

            record = root / '.sdlc'
            if record.is_dir():
                shutil.copytree(record, out / f'turn-{index}-artifacts', symlinks=True)
            _save_workspace_copy(root, out / f'turn-{index}-workspace')
            (out / f'turn-{index}.diff').write_text(_collect_git_diffs(root), encoding='utf-8')
            (out / f'turn-{index}.snapshot.json').write_text(json.dumps(after_turn, indent=2), encoding='utf-8')
            results.append(turn_row)
            if turn_row['errors']:
                break
    finally:
        shutil.rmtree(scratch_dir, ignore_errors=True)
    return _finalize_case_result(case, host, plugin, results, metric_rows)


def rescore_variant_dir(run_dir, pricing=None):
    """Recompute all deterministic grades, probes, mutations, forensics and costs offline."""
    run_dir = Path(run_dir).resolve()
    manifest_path = run_dir / 'run_manifest.json'
    report_path = run_dir / 'report.json'
    if not manifest_path.is_file() or not report_path.is_file():
        raise ValueError(f'{run_dir} is missing run_manifest.json or report.json')
    manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
    old_report = json.loads(report_path.read_text(encoding='utf-8'))
    host = manifest['host']
    cases_by_id = {c['id']: c for c in json.loads((HERE / 'host_cases.json').read_text(encoding='utf-8'))['cases']}
    if pricing is None and manifest.get('pricing_policy'):
        pricing = {'schema_version': 1, **manifest['pricing_policy']}

    new_results = []
    for old_case in old_report.get('results', []):
        cid = old_case['case']
        rep = old_case.get('repetition', 1)
        cell_dir = run_dir / f'{cid}-{rep}'
        case_file = cell_dir / 'case.json'
        case = json.loads(case_file.read_text(encoding='utf-8')) if case_file.is_file() else cases_by_id[cid]
        record_rel = case_record_dir(case)
        baseline = json.loads((cell_dir / 'baseline.snapshot.json').read_text(encoding='utf-8'))
        approved_artifacts = {}
        before_turn = baseline
        turn_rows, metric_rows = [], []
        for old_turn in old_case.get('turns', []):
            idx = old_turn['turn']
            turn_spec = case['turns'][idx - 1]
            ws_dir = cell_dir / f'turn-{idx}-workspace'
            if not ws_dir.is_dir():
                raise ValueError(f'cannot rescore {cell_dir}: turn-{idx}-workspace was not saved')
            trace = (cell_dir / f'turn-{idx}.jsonl').read_text(encoding='utf-8', errors='replace')
            turn_row, metric_row, after_turn = _evaluate_turn_artifacts(
                ws_dir, baseline, before_turn, approved_artifacts, turn_spec, trace, host,
                record_rel, cell_dir, idx, old_turn.get('exit_code', 0),
                bool(old_turn.get('timed_out')), old_turn.get('duration_seconds'),
                pricing=pricing, initial_heads=json.loads((cell_dir / 'initial_heads.json').read_bytes())
                if (cell_dir / 'initial_heads.json').exists() else None,
                saved_git=json.loads((cell_dir / f'turn-{idx}.git.json').read_bytes())
                if (cell_dir / f'turn-{idx}.git.json').exists() else {},
            )
            before_turn = after_turn
            turn_rows.append(turn_row)
            metric_rows.append(metric_row)
            if turn_row['errors']:
                break
        plugin_val = None if old_case.get('plugin') == 'none' else old_case.get('plugin')
        rescored_case = _finalize_case_result(case, host, plugin_val, turn_rows, metric_rows)
        rescored_case['repetition'] = rep
        new_results.append(rescored_case)

    updated = {
        **old_report,
        'rescored': True,
        'rescored_at_utc': datetime.now(timezone.utc).isoformat(),
        'pricing_policy': ({
            'currency': pricing.get('currency'),
            'effective_date': pricing.get('effective_date'),
            'models': pricing.get('models'),
        } if pricing else old_report.get('pricing_policy')),
        'pass_rate': sum(r['passed'] for r in new_results) / len(new_results) if new_results else 0.0,
        'results': new_results,
    }
    report_path.write_text(json.dumps(updated, indent=2), encoding='utf-8')
    return updated


def rescore_target(target_dir, pricing=None):
    target_dir = Path(target_dir).resolve()
    if (target_dir / 'matrix_manifest.json').is_file():
        matrix = json.loads((target_dir / 'matrix_manifest.json').read_text(encoding='utf-8'))
        summaries = {}
        for label in matrix.get('variants', {}):
            rep = rescore_variant_dir(target_dir / label, pricing=pricing)
            summaries[label] = rep['pass_rate']
            print(f"RESCORED {label}: pass_rate={rep['pass_rate']:.1%} ({len(rep['results'])} runs)")
        return 0
    rep = rescore_variant_dir(target_dir, pricing=pricing)
    print(f"RESCORED {target_dir.name}: pass_rate={rep['pass_rate']:.1%} ({len(rep['results'])} runs)")
    return 0


def run_selftest(quiet=False):
    cases = json.loads((HERE / 'host_cases.json').read_text(encoding='utf-8'))['cases']
    failures = []
    failures += selftest_tree_kill(_tree_kill)
    failures += selftest_isolation_and_blinding(cases, host_command, isolated_host_env, PLUGIN)
    failures += selftest_reference_pairs()
    if not quiet:
        if failures:
            for item in failures:
                print(f'FAIL [selftest]: {item}')
            print(f'SELFTEST FAILED: {len(failures)} broken instrument(s)')
        else:
            print(f'PASS: pre-spend selftest ({len(cases)} host cases blinded, tree-kill, forensics, mutations & probes calibrated)')
    return failures


def _parse_variants(args, parser):
    if not args.variant:
        plugin = None if args.no_plugin else args.plugin.resolve()
        if plugin and not (plugin / 'skills/sdlc-work/SKILL.md').is_file():
            parser.error('plugin folder has no sdlc-work skill')
        return [('single', plugin)]
    variants = []
    seen = set()
    for spec in args.variant:
        label, sep, raw_path = spec.partition('=')
        if not sep or not label.strip() or not raw_path.strip():
            parser.error(f'invalid --variant {spec!r}; expected LABEL=PLUGIN_PATH or LABEL=none')
        label = label.strip()
        if label in seen:
            parser.error(f'duplicate --variant label: {label}')
        seen.add(label)
        if raw_path.strip().lower() == 'none':
            plugin = None
        else:
            plugin = Path(raw_path.strip()).expanduser().resolve()
            if not (plugin / 'skills/sdlc-work/SKILL.md').is_file():
                parser.error(f'variant {label!r} plugin folder has no sdlc-work skill: {plugin}')
        variants.append((label, plugin))
    return variants


def _write_variant_manifest(var_dir, host, host_ver, plugin, selected_cases, args, pricing, interleaved=False):
    manifest = {
        'schema_version': 2, 'coding_model': args.coding_model, 'study': args.study,
        'created_at_utc': datetime.now(timezone.utc).isoformat(),
        'host': host,
        'host_cli_version': host_ver,
        'interleaved_matrix': interleaved,
        'isolation': {
            'outside_git_tempdir': True,
            'claude_setting_sources': 'project,local' if host == 'claude' else None,
            'strict_mcp_config': host == 'claude',
            'disable_claude_mds': host == 'claude',
            'disable_auto_memory': host == 'claude',
        },
        'plugin_mode': plugin_loading_mode(host, plugin),
        'runner_git': git_metadata(ROOT),
        'plugin_git': git_metadata(plugin),
        'python_version': platform.python_version(),
        'case_ids': [case['id'] for case in selected_cases],
        'repetitions': args.runs,
        'timeout_seconds': args.timeout,
        'plugin_sha256': plugin_digest(plugin) if plugin else None,
        'model_routing_policy': load_model_routing_policy(plugin),
        'model_routing_policy_source': 'selected_plugin' if plugin else 'none',
        'pricing_policy': ({
            'currency': pricing.get('currency'),
            'effective_date': pricing.get('effective_date'),
            'models': pricing.get('models'),
        } if pricing else None),
    }
    var_dir.mkdir(parents=True, exist_ok=False)
    (var_dir / 'run_manifest.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--selftest', action='store_true', help='verify scorers, probes, mutations, blinding and tree-kill offline')
    parser.add_argument('--rescore', type=Path, help='recompute deterministic grades and metrics offline from a kept run dir')
    parser.add_argument('--study', choices=['context', 'planning', 'inline'], help='interleave Session 1 and isolated variants')
    parser.add_argument('--coding-model', help='fixed host model for each arm')
    parser.add_argument('--suite', choices=['workflow', 'routing-dev', 'routing-test'], default='workflow')
    parser.add_argument('--host', choices=['claude', 'cursor'])
    parser.add_argument('--case', action='append', help='case ID; omit to run all')
    parser.add_argument('--runs', type=int, default=1)
    parser.add_argument('--timeout', type=int, default=180)
    parser.add_argument('--output', type=Path, help='new directory for run evidence')
    parser.add_argument('--plugin', type=Path, default=PLUGIN, help='plugin folder for single-variant run')
    parser.add_argument('--variant', action='append', metavar='LABEL=PATH',
                        help='interleaved multi-arm matrix variant (e.g. baseline=/old/plugins/ai-sdlc or control=none)')
    parser.add_argument('--pricing-file', type=Path, help='dated model token pricing JSON; omit when unavailable')
    parser.add_argument('--no-plugin', action='store_true', help='baseline; use a clean host profile with no user SDLC plugin')
    parser.add_argument('--no-warmup', action='store_true', help='skip prompt-cache warmup call before live execution')
    parser.add_argument('--skip-selftest', action='store_true', help='skip automatic pre-spend instrument selftest')
    args = parser.parse_args()

    if args.selftest:
        return 1 if run_selftest(quiet=False) else 0

    try:
        pricing = load_pricing(args.pricing_file) if args.pricing_file else None
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        parser.error(f'invalid --pricing-file: {exc}')

    if args.rescore:
        return rescore_target(args.rescore, pricing=pricing)

    if not args.host or not args.output:
        parser.error('--host and --output are required unless running --selftest or --rescore')
    if args.runs < 1 or args.timeout < 1:
        parser.error('--runs and --timeout must be positive')

    if not args.skip_selftest:
        failures = run_selftest(quiet=True)
        if failures:
            for item in failures:
                print(f'FAIL [pre-spend selftest]: {item}', file=sys.stderr)
            sys.exit('instruments broken; refusing to spend on host API')

    if args.study:
        if args.variant or args.no_plugin or not args.coding_model or args.runs < 2:
            parser.error('--study needs --coding-model and repeated runs, without --variant or --no-plugin')
        workspace = tempfile.TemporaryDirectory(prefix="plugins-")
        variants = prepare_variants(Path(workspace.name), args.plugin.resolve(), args.study)
    else:
        variants = _parse_variants(args, parser)
    if not host_command(args.host, variants[0][1], '')[0]:
        parser.error('host executable not installed')

    cases = json.loads((HERE / 'host_cases.json').read_text(encoding='utf-8'))['cases']
    if args.suite.startswith('routing-'):
        cases = routing_cases(args.suite.split('-')[1])
    elif args.study:
        cases.append(review_case())
    ids = {c['id'] for c in cases}
    if args.case and not set(args.case) <= ids:
        parser.error('unknown --case')
    selected_cases = [case for case in cases if not args.case or case['id'] in args.case]

    output = args.output.resolve()
    is_matrix = bool(args.variant or args.study)
    control = BASELINE if args.study == 'context' else plugin_digest(variants[0][1]) if args.study else None
    controls = {'baseline': control, 'study': args.study, 'suite': args.suite,
                'coding_model': args.coding_model,
                'planning_turns': {c['id']: {str(i): [t['stage'], t['planning_risk']]
                     for i, t in enumerate(c['turns'], 1) if 'planning_risk' in t} for c in selected_cases},
                'tasks_sha256': hashlib.sha256(json.dumps(selected_cases, sort_keys=True).encode()).hexdigest(),
                'fixtures_sha256': hashlib.sha256((HERE / "fixtures.py").read_bytes()).hexdigest()}
    host_ver = host_cli_version(args.host)

    if not args.no_warmup:
        warm_cache(args.host, args.timeout)

    if not is_matrix:
        _label, plugin = variants[0]
        manifest = _write_variant_manifest(output, args.host, host_ver, plugin, selected_cases, args, pricing, interleaved=False)
        results = []
        for case in selected_cases:
            for repeat in range(args.runs):
                result = run_case(case, args.host, plugin, output / f"{case['id']}-{repeat + 1}", args.timeout, pricing, args.coding_model)
                result['repetition'] = repeat + 1
                results.append(result)
                print(f"{'PASS' if result['passed'] else 'FAIL'}: {case['id']} #{repeat + 1}", flush=True)
        report = {
            'schema_version': 2, 'host': args.host, 'host_cli_version': manifest['host_cli_version'],
            'plugin_mode': manifest['plugin_mode'], 'pricing_policy': manifest['pricing_policy'],
            'plugin_sha256': manifest['plugin_sha256'], 'model_routing_policy': manifest['model_routing_policy'],
            'manifest': 'run_manifest.json', 'controls': controls,
            'pass_rate': sum(r['passed'] for r in results) / len(results), 'results': results,
        }
        (output / 'report.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
        return 0 if all(r['passed'] for r in results) else 1

    # Interleaved multi-variant matrix mode (ABBA counterbalanced order across repetitions).
    output.mkdir(parents=True, exist_ok=False)
    manifests, results_by_label = {}, {label: [] for label, _ in variants}
    for label, plugin in variants:
        manifests[label] = _write_variant_manifest(
            output / label, args.host, host_ver, plugin, selected_cases, args, pricing, interleaved=True
        )
    schedule_log = []
    for repeat in range(args.runs):
        ordered_variants = variants if repeat % 2 == 0 else list(reversed(variants))
        for case in selected_cases:
            for label, plugin in ordered_variants:
                cell_out = output / label / f"{case['id']}-{repeat + 1}"
                result = run_case(case, args.host, plugin, cell_out, args.timeout, pricing, args.coding_model)
                result['repetition'] = repeat + 1
                results_by_label[label].append(result)
                schedule_log.append({'repetition': repeat + 1, 'case': case['id'], 'variant': label, 'passed': result['passed']})
                print(f"{'PASS' if result['passed'] else 'FAIL'}: [{label}] {case['id']} #{repeat + 1}", flush=True)

    all_passed = True
    for label, _plugin in variants:
        rows = sorted(results_by_label[label], key=lambda r: (r['case'], r['repetition']))
        manifest = manifests[label]
        report = {
            'schema_version': 2, 'host': args.host, 'host_cli_version': manifest['host_cli_version'],
            'plugin_mode': manifest['plugin_mode'], 'pricing_policy': manifest['pricing_policy'],
            'plugin_sha256': manifest['plugin_sha256'], 'model_routing_policy': manifest['model_routing_policy'],
            'manifest': 'run_manifest.json', 'controls': controls, 'interleaved_matrix': True,
            'pass_rate': sum(r['passed'] for r in rows) / len(rows), 'results': rows,
        }
        (output / label / 'report.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
        if not all(r['passed'] for r in rows):
            all_passed = False

    matrix_manifest = {
        'schema_version': 1,
        'created_at_utc': datetime.now(timezone.utc).isoformat(),
        'host': args.host,
        'host_cli_version': host_ver,
        'repetitions': args.runs,
        'case_ids': [c['id'] for c in selected_cases],
        'variants': {label: {'plugin': str(p) if p else 'none', 'report': f'{label}/report.json'} for label, p in variants},
        'schedule': schedule_log,
    }
    (output / 'matrix_manifest.json').write_text(json.dumps(matrix_manifest, indent=2), encoding='utf-8')
    return 0 if all_passed else 1


if __name__ == '__main__':
    sys.exit(main())
