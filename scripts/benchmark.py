"""Run FeeLoop on several freshly generated held-out datasets (seeds it was never tuned on).

  python scripts/benchmark.py --seeds 101 202 303 404 505
"""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from evaluate import evaluate  # noqa: E402
from generate_data import build  # noqa: E402
from feeloop.agent import run  # noqa: E402
from feeloop.config import Settings  # noqa: E402
from feeloop.store import Store  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", type=int, nargs="+", default=[101, 202, 303, 404, 505])
    ap.add_argument("--students", type=int, default=300)
    a = ap.parse_args()
    rows = []
    for seed in a.seeds:
        with tempfile.TemporaryDirectory() as tmp:
            data = build(a.students, seed, hard=True)
            for k, v in data.items():
                (Path(tmp) / f"{k}.json").write_text(json.dumps(v))
            s = Settings()
            s.data_dir, s.db_path = Path(tmp), Path(tmp) / "b.db"
            st = Store(s.db_path)
            out = run(s, store=st, use_llm=False)
            ev = evaluate(out["cases"], data["ground_truth"])
            fail_safe = sum(1 for e in ev["errors"] if e["got"] == "ESCALATE")
            rows.append({"seed": seed, "receipts": ev["receipts_scored"], "accuracy": ev["decision_accuracy"],
                         "errors": len(ev["errors"]), "errors_that_failed_safe": fail_safe,
                         "wrong_refund_rs": ev["money_safety"]["rupees_wrongly_refunded"],
                         "wrong_student_rs": ev["money_safety"]["rupees_posted_to_wrong_student"],
                         "per_min": out["summary"]["throughput_per_min"]})
            st.db.close()
    print(f"{'seed':>5} {'receipts':>8} {'accuracy':>9} {'errors':>6} {'failed safe':>11} {'wrong refund':>12} {'wrong student':>13}")
    for r in rows:
        print(f"{r['seed']:>5} {r['receipts']:>8} {r['accuracy'] * 100:>8.1f}% {r['errors']:>6} "
              f"{r['errors_that_failed_safe']:>11} {r['wrong_refund_rs']:>12,.0f} {r['wrong_student_rs']:>13,.0f}")
    tot = sum(r["receipts"] for r in rows)
    acc = sum(r["accuracy"] * r["receipts"] for r in rows) / tot
    print(f"\nall: {tot} receipts, accuracy {acc * 100:.2f}%, errors {sum(r['errors'] for r in rows)} "
          f"({sum(r['errors_that_failed_safe'] for r in rows)} failed safe), "
          f"wrong refunds ₹{sum(r['wrong_refund_rs'] for r in rows):,.0f}, "
          f"wrong student ₹{sum(r['wrong_student_rs'] for r in rows):,.0f}")
    (ROOT / "reports").mkdir(exist_ok=True)
    (ROOT / "reports" / "benchmark.json").write_text(json.dumps(rows, indent=1))


if __name__ == "__main__":
    main()
