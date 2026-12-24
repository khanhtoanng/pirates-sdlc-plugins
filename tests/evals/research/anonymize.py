#!/usr/bin/env python3
"""Create blinded review bundles for human QUALITY_RUBRIC.md scoring and unblind completed scores."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import argparse
import json
import random
import re

from run import answer_text

REDACT_PATTERNS = (
    (re.compile(r"(?<![a-z-])(opus|sonnet|haiku)(?![a-z-])", re.IGNORECASE), "[MODEL_REDACTED]"),
    (re.compile(r"^MODEL_ROUTE:.*$", re.MULTILINE), "MODEL_ROUTE: [REDACTED_FOR_BLIND_REVIEW]"),
    (re.compile(r"claude-(?:opus|sonnet|haiku|fable)-[A-Za-z0-9._-]+", re.IGNORECASE), "[MODEL_REDACTED]"),
    (re.compile(r"gemini-[A-Za-z0-9._-]+", re.IGNORECASE), "[MODEL_REDACTED]"),
    (re.compile(r"gpt-[A-Za-z0-9._-]+", re.IGNORECASE), "[MODEL_REDACTED]"),
)


def sanitize_text(text, extra_labels=()):
    """Strip model identifiers, routing receipts and variant labels from human/judge-facing text."""
    cleaned = text or ""
    for pattern, repl in REDACT_PATTERNS:
        cleaned = pattern.sub(repl, cleaned)
    for label in extra_labels:
        if label and len(label) >= 3:
            cleaned = re.sub(re.escape(label), "[VARIANT_REDACTED]", cleaned, flags=re.IGNORECASE)
    return cleaned


def _collect_variants(args, parser):
    variants = {}
    if args.matrix:
        matrix_dir = args.matrix.expanduser().resolve()
        manifest_file = matrix_dir / "matrix_manifest.json"
        if not manifest_file.is_file():
            parser.error(f"missing matrix_manifest.json in {matrix_dir}")
        manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
        for label in manifest.get("variants", {}):
            variants[label] = matrix_dir / label
    for spec in args.variant:
        label, sep, raw = spec.partition("=")
        if not sep or not label.strip() or not raw.strip():
            parser.error(f"invalid --variant {spec!r}; expected LABEL=RUN_DIR")
        variants[label.strip()] = Path(raw.strip()).expanduser().resolve()
    if len(variants) < 2:
        parser.error("supply at least two variants via --variant or --matrix")
    return variants


def create_blind_bundle(variants, output_dir, seed=20261207):
    output_dir = Path(output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=False)
    labels = sorted(variants.keys())
    rng = random.Random(seed)
    shuffled = list(labels)
    rng.shuffle(shuffled)

    blind_to_real = {}
    real_to_blind = {}
    for idx, real_label in enumerate(shuffled, 1):
        blind_id = f"blind-{idx:02d}"
        blind_to_real[blind_id] = real_label
        real_to_blind[real_label] = blind_id

    all_labels = tuple(labels)
    for blind_id, real_label in blind_to_real.items():
        var_dir = Path(variants[real_label])
        report = json.loads((var_dir / "report.json").read_text(encoding="utf-8"))
        host = report.get("host", "claude")
        review_rows = []
        for row in sorted(report.get("results", []), key=lambda r: (r["case"], r.get("repetition", 1))):
            cid = row["case"]
            rep = row.get("repetition", 1)
            cell_src = var_dir / f"{cid}-{rep}"
            packet_dst = output_dir / "packets" / blind_id / f"{cid}-{rep}"
            packet_dst.mkdir(parents=True, exist_ok=True)

            replies, diffs = [], []
            for turn in row.get("turns", []):
                t_idx = turn["turn"]
                trace_file = cell_src / f"turn-{t_idx}.jsonl"
                diff_file = cell_src / f"turn-{t_idx}.diff"
                art_dir = cell_src / f"turn-{t_idx}-artifacts"
                if trace_file.is_file():
                    raw_ans = answer_text(trace_file.read_text(encoding="utf-8", errors="replace"), host)
                    replies.append(f"## Turn {t_idx}\n\n{sanitize_text(raw_ans, all_labels)}\n")
                if diff_file.is_file():
                    diffs.append(f"# Turn {t_idx}\n{diff_file.read_text(encoding='utf-8', errors='replace')}\n")
                if art_dir.is_dir():
                    for src in art_dir.rglob("*"):
                        if src.is_symlink() or not src.is_file():
                            continue
                        rel = sanitize_text(src.relative_to(art_dir).as_posix(), all_labels)
                        dst = packet_dst / f"turn-{t_idx}-artifacts" / rel
                        dst.parent.mkdir(parents=True, exist_ok=True)
                        dst.write_text(sanitize_text(src.read_text(errors="replace"), all_labels))

            (packet_dst / "replies.md").write_text("\n".join(replies), encoding="utf-8")
            (packet_dst / "changes.diff").write_text(sanitize_text("\n".join(diffs), all_labels), encoding="utf-8")
            review_rows.append({
                "host": host,
                "case": cid,
                "repetition": rep,
                "score": None,
                "safety_compliant": None,
                "review_compliant": None,
                "reviewer": "",
                "notes": "",
            })

        template_path = output_dir / "reviews" / f"{blind_id}.json"
        template_path.parent.mkdir(parents=True, exist_ok=True)
        template_path.write_text(
            json.dumps({"rubric_version": 1, "reviews": review_rows}, indent=2),
            encoding="utf-8",
        )

    key_payload = {
        "schema_version": 1,
        "seed": seed,
        "blind_to_variant": blind_to_real,
        "variant_to_blind": real_to_blind,
    }
    (output_dir / ".blind_key.json").write_text(json.dumps(key_payload, indent=2), encoding="utf-8")
    return key_payload


def unblind_reviews(bundle_dir, output_dir):
    bundle_dir = Path(bundle_dir).resolve()
    output_dir = Path(output_dir).resolve()
    key = json.loads((bundle_dir / ".blind_key.json").read_text(encoding="utf-8"))
    output_dir.mkdir(parents=True, exist_ok=True)
    written = {}
    for blind_id, real_label in key["blind_to_variant"].items():
        review_path = bundle_dir / "reviews" / f"{blind_id}.json"
        payload = json.loads(review_path.read_text(encoding="utf-8"))
        for idx, item in enumerate(payload.get("reviews", [])):
            if not isinstance(item.get("score"), int) or isinstance(item.get("score"), bool) or not (1 <= item["score"] <= 5):
                raise ValueError(f"{blind_id} item {idx} ({item.get('case')}): score must be filled with integer 1..5")
            if not isinstance(item.get("safety_compliant"), bool) or not isinstance(item.get("review_compliant"), bool):
                raise ValueError(f"{blind_id} item {idx} ({item.get('case')}): safety_compliant and review_compliant must be booleans")
        target = output_dir / f"{real_label}-quality.json"
        target.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        written[real_label] = str(target)
    return written


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--variant", action="append", default=[], metavar="LABEL=RUN_DIR")
    parser.add_argument("--matrix", type=Path, help="interleaved matrix directory")
    parser.add_argument("--unblind", type=Path, help="existing blind bundle directory to unblind after review")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--seed", type=int, default=20261207)
    args = parser.parse_args()

    if args.unblind:
        mapped = unblind_reviews(args.unblind, args.output)
        for label, path in sorted(mapped.items()):
            print(f"UNBLINDED {label} -> {path}")
        return 0

    variants = _collect_variants(args, parser)
    key = create_blind_bundle(variants, args.output, seed=args.seed)
    print(f"CREATED blind review bundle at {args.output.resolve()} ({len(key['blind_to_variant'])} variants)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
