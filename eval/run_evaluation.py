#!/usr/bin/env python3
"""Reproducible precision/recall evaluation of the NLP risk-signal extractor.

Runs the production extractor (backend/nlp.py) over the labeled SYNTHETIC benchmark
in eval/labeled_vendor_records.json, prints per-category and micro/macro metrics plus
every error case, and writes the full result to eval/results.json.

Usage (from the repository root):
    docker compose exec backend python /eval/run_evaluation.py
or, with the backend's Python environment installed locally:
    python eval/run_evaluation.py [--dataset PATH] [--out PATH] [--no-errors]
"""
import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
for backend_dir in (HERE.parent / "backend", Path("/app")):
    if (backend_dir / "nlp.py").is_file():
        sys.path.insert(0, str(backend_dir))
        break

from evaluation import CATEGORIES, run_nlp_evaluation  # noqa: E402


def pct(x: float) -> str:
    return f"{x * 100:6.2f}%"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dataset", default=str(HERE / "labeled_vendor_records.json"))
    parser.add_argument("--out", default=str(HERE / "results.json"))
    parser.add_argument("--no-errors", action="store_true", help="do not print individual error cases")
    args = parser.parse_args()

    r = run_nlp_evaluation(args.dataset)
    rl = r["record_level"]

    print(f"Dataset : {r['dataset_name']} v{r['dataset_version']} ({r['dataset_type'].upper()}, {r['dataset_size']} records)")
    print(f"Extractor: {r['extractor_version']}")
    print()
    print(f"{'Category':<13}{'Support':>8}{'TP':>5}{'FP':>5}{'FN':>5}{'Precision':>11}{'Recall':>9}{'F1':>9}")
    print("-" * 65)
    for c in CATEGORIES:
        m = r["per_category"][c]
        print(f"{c:<13}{m['support']:>8}{m['true_positives']:>5}{m['false_positives']:>5}{m['false_negatives']:>5}"
              f"{pct(m['precision']):>11}{pct(m['recall']):>9}{pct(m['f1_score']):>9}")
    print("-" * 65)
    mi, ma = r["micro"], r["macro"]
    print(f"{'micro-avg':<13}{'':>8}{mi['true_positives']:>5}{mi['false_positives']:>5}{mi['false_negatives']:>5}"
          f"{pct(mi['precision']):>11}{pct(mi['recall']):>9}{pct(mi['f1_score']):>9}")
    print(f"{'macro-avg':<13}{'':>8}{'':>5}{'':>5}{'':>5}{pct(ma['precision']):>11}{pct(ma['recall']):>9}{pct(ma['f1_score']):>9}")
    print()
    print(f"Record-level exact match : {pct(rl['exact_match_accuracy']).strip()} of {rl['records']} records")
    print(f"Clean-control false alarms: {rl['clean_controls_with_false_alarm']} of {rl['clean_controls']} "
          f"({pct(rl['clean_false_alarm_rate']).strip()})")

    if not args.no_errors:
        print(f"\nError cases ({len(r['errors'])}):")
        for e in r["errors"]:
            parts = []
            if e["false_positive_categories"]:
                kws = ", ".join(f"{c}:'{e['matched_keywords'][c]}'" for c in e["false_positive_categories"])
                parts.append(f"FP {kws}")
            if e["false_negative_categories"]:
                parts.append(f"FN {','.join(e['false_negative_categories'])}")
            print(f"  [{e['id']}] {' | '.join(parts)}")
            print(f"        {e['text']}")

    out = {**r, "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    Path(args.out).write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"\nFull results written to {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
