from __future__ import annotations

from dataclasses import asdict
import hashlib
import json
from pathlib import Path
import subprocess

from sensitive_paths import is_sensitive as is_sensitive_path

from .contracts import LintViolation, RootSnapshot, SnapshotPacket

def _git_out(root: Path, args: list[str]) -> str:
    return subprocess.run(
        ["git", "-C", str(root), *args],
        capture_output=True,
        text=True,
        check=True,
        timeout=10,
    ).stdout


def capture_snapshot(roots: list[Path], baseline: Path | None = None) -> SnapshotPacket:
    snapshots: list[RootSnapshot] = []
    for raw_root in sorted((Path(r).resolve() for r in roots), key=lambda p: p.as_posix()):
        try:
            try:
                head = _git_out(raw_root, ["rev-parse", "--verify", "HEAD^{commit}"]).strip()
            except subprocess.CalledProcessError:
                ref = _git_out(raw_root, ["symbolic-ref", "--no-recurse", "HEAD"]).strip()
                _git_out(raw_root, ["check-ref-format", ref])
                # Only a missing local branch is unborn. Broken refs and object errors fail closed.
                lookup = subprocess.run(["git", "-C", str(raw_root), "show-ref", "--exists", ref],
                                        capture_output=True, timeout=10)
                if not ref.startswith("refs/heads/") or lookup.returncode != 2:
                    raise
                head, branch = "UNBORN", ref.removeprefix("refs/heads/")
            else:
                branch = _git_out(raw_root, ["rev-parse", "--abbrev-ref", "HEAD"]).strip()
            # Review must not expose a staged secret or quietly omit part of a tracked change.
            excluded = set()
            if baseline:
                from .baseline import exclusions
                excluded = exclusions(raw_root, head, baseline)
            filters = [":(exclude,literal)" + name for name in sorted(excluded)]
            for flags in (["--cached"], []):
                changed = _git_out(raw_root, ["diff", *flags, "--no-ext-diff", "--no-renames",
                                             "--name-only", "-z", "--", ".", ":(exclude).sdlc", *filters])
                if any(is_sensitive_path(Path(name)) for name in changed.split("\0") if name):
                    raise ValueError(LintViolation("SENSITIVE_DIFF", "Sensitive tracked path in review scope",
                                                   "Resolve sensitive changes separately before review").format())
            staged = _git_out(
                raw_root, ["diff", "--binary", "--cached", "--no-ext-diff", "--", ".", ":(exclude).sdlc", *filters]
            )
            unstaged = _git_out(
                raw_root, ["diff", "--binary", "--no-ext-diff", "--", ".", ":(exclude).sdlc", *filters]
            )
            untracked_raw = _git_out(
                raw_root, ["ls-files", "-z", "--others", "--exclude-standard"]
            ).split("\0")
        except (OSError, subprocess.SubprocessError) as exc:
            raise ValueError(
                LintViolation(
                    "GIT_SNAPSHOT_FAILED",
                    f"Failed to inspect Git root '{raw_root}': {exc}",
                    "Ensure every selected root is an accessible Git worktree",
                ).format()
            ) from exc

        untracked_entries: list[dict[str, str]] = []
        for rel_str in sorted(untracked_raw):
            rel = Path(rel_str)
            if not rel_str or ".sdlc" in rel.parts or is_sensitive_path(rel):
                continue
            if rel.as_posix() in excluded:
                continue
            full = raw_root / rel
            if not full.is_file() or full.is_symlink():
                continue
            data = full.read_bytes()
            file_sha = hashlib.sha256(data).hexdigest()
            preview = "<binary>" if b"\x00" in data else data.decode("utf-8", errors="replace")
            untracked_entries.append({
                "path": rel.as_posix(),
                "sha256": file_sha,
                "content": preview,
            })

        snapshots.append(
            RootSnapshot(
                root_name=raw_root.name,
                branch=branch,
                head=head,
                staged_diff=staged,
                unstaged_diff=unstaged,
                untracked_files=untracked_entries,
            )
        )

    canonical_bytes = json.dumps(
        [asdict(s) for s in snapshots], sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")
    digest = hashlib.sha256(canonical_bytes).hexdigest()
    return SnapshotPacket(schema_version=1, roots=snapshots, sha256=digest)


def verify_snapshot(roots: list[Path], expected_sha256: str, baseline: Path | None = None) -> list[LintViolation]:
    current = capture_snapshot(roots, baseline)
    if current.sha256 != expected_sha256.strip().lower():
        return [
            LintViolation(
                "SNAPSHOT_DRIFT",
                f"Live snapshot SHA-256 ({current.sha256[:12]}) differs from pinned review digest ({expected_sha256[:12]})",
                "Invalidate stale review, re-run Developer verification, and dispatch a fresh Reviewer on the new snapshot",
            )
        ]
    return []


# --- 5. Stage Artifact Linter ---
