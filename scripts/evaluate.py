"""Score a FeeLoop run against ground truth and write reports/eval_report.{md,json}.

  python scripts/evaluate.py            # rules + fuzzy only
  python scripts/evaluate.py --llm      # also use the LLM tie-break (needs ANTHROPIC_API_KEY)
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from feeloop import models as M  # noqa: E402
from feeloop.agent import run  # noqa: E402
from feeloop.config import Settings  # noqa: E402
from feeloop.store import Store  # noqa: E402


def evaluate(cases: list[dict], truth: list[dict]) -> dict:
    gt = {t["ref"]: t for t in truth}
    pred = {c["ref"]: c for c in cases}
    refs = [r for r in gt if r in pred]

    def ok(r):
        if pred[r]["action"] != gt[r]["expected_action"]:
            return False
        if gt[r]["expected_action"] == M.SPLIT_SIBLINGS:   # the split must go to the right children
            return sorted(x["student_id"] for x in pred[r].get("splits", [])) == gt[r].get("expected_splits")
        return True

    correct = [r for r in refs if ok(r)]
    confusion = defaultdict(Counter)
    for r in refs:
        confusion[gt[r]["expected_action"]][pred[r]["action"]] += 1

    per_action = {}
    for a in M.ALL_ACTIONS:
        tp = sum(1 for r in refs if pred[r]["action"] == a and gt[r]["expected_action"] == a)
        fp = sum(1 for r in refs if pred[r]["action"] == a and gt[r]["expected_action"] != a)
        fn = sum(1 for r in refs if pred[r]["action"] != a and gt[r]["expected_action"] == a)
        if tp + fp + fn == 0:
            continue
        per_action[a] = {"support": tp + fn, "precision": round(tp / (tp + fp), 3) if tp + fp else None,
                         "recall": round(tp / (tp + fn), 3) if tp + fn else None}

    # identification: only where a human could know the student and FeeLoop committed to one
    id_refs = [r for r in refs if gt[r]["true_student_id"] and gt[r]["expected_action"] not in (M.ESCALATE, M.SPLIT_SIBLINGS)]
    id_correct = [r for r in id_refs if pred[r]["student_id"] == gt[r]["true_student_id"]]
    wrong_student = [r for r in refs if pred[r]["student_id"] and gt[r]["true_student_id"]
                     and pred[r]["student_id"] != gt[r]["true_student_id"]]
    soft = [r for r in refs if pred[r]["identification"]["method"] in ("fuzzy_name", "llm_tiebreak")]
    soft_ok = [r for r in soft if pred[r]["student_id"] == gt[r]["true_student_id"]]

    money_out = {M.REFUND, M.RECORD_AND_REFUND_EXCESS}
    wrong_refund_rs = sum(pred[r]["excess"] for r in refs
                          if pred[r]["action"] in money_out and gt[r]["expected_action"] not in money_out)
    # money booked against the wrong child: recorded amount plus any credit carried to that child's next term
    wrong_record_rs = sum(pred[r]["applied"] + (pred[r]["excess"] if pred[r]["action"] in
                          (M.ADJUST, M.RECORD_AND_ADJUST_EXCESS) else 0)
                          for r in wrong_student if pred[r]["action"] not in (M.ESCALATE, M.NO_ACTION))
    missed_dup_rs = sum(pred[r]["amount"] for r in refs if gt[r]["expected_action"] in (M.ADJUST, M.REFUND)
                        and pred[r]["action"] not in (M.ADJUST, M.REFUND, M.ESCALATE))
    by_scenario = defaultdict(lambda: [0, 0])
    for r in refs:
        by_scenario[gt[r]["scenario"]][1] += 1
        if ok(r):
            by_scenario[gt[r]["scenario"]][0] += 1

    errors = [{"ref": r, "scenario": gt[r]["scenario"], "expected": gt[r]["expected_action"],
               "got": pred[r]["action"], "true_student": gt[r]["true_student_id"],
               "got_student": pred[r]["student_id"], "method": pred[r]["identification"]["method"],
               "evidence": pred[r]["identification"]["evidence"]} for r in refs if r not in correct]
    unresolved = [{"ref": c["ref"], "amount": c["amount"], "action": c["action"],
                   "status": c["execution"]["status"], "why": c["execution"]["detail"] or c["reason"]}
                  for c in cases if c["execution"]["status"] in ("ESCALATED", "FAILED", "PENDING_APPROVAL", "HALTED")]
    return {
        "receipts_scored": len(refs),
        "decision_accuracy": round(len(correct) / len(refs), 4),
        "identification_accuracy": round(len(id_correct) / len(id_refs), 4) if id_refs else None,
        "soft_matches": {"count": len(soft), "correct": len(soft_ok)},
        "money_safety": {"rupees_wrongly_refunded": wrong_refund_rs,
                         "rupees_posted_to_wrong_student": wrong_record_rs,
                         "rupees_of_duplicates_missed": missed_dup_rs},
        "per_action": per_action,
        "by_scenario": {k: {"correct": v[0], "total": v[1]} for k, v in sorted(by_scenario.items())},
        "confusion": {k: dict(v) for k, v in confusion.items()},
        "errors": errors,
        "unresolved_exceptions": unresolved,
    }


def to_markdown(summary: dict, ev: dict) -> str:
    L = ["# FeeLoop evaluation report", "",
         f"Receipts scored: **{ev['receipts_scored']}**  ",
         f"Decision accuracy: **{ev['decision_accuracy'] * 100:.1f}%**  ",
         f"Identification accuracy (where the student is knowable): **{(ev['identification_accuracy'] or 0) * 100:.1f}%**  ",
         f"Soft (fuzzy or LLM) matches: {ev['soft_matches']['correct']}/{ev['soft_matches']['count']} correct  ",
         f"Throughput: **{summary['throughput_per_min']:,} receipts/min** (end to end, incl. audit writes)", "",
         "## Money safety", "",
         f"- Wrongly refunded: ₹{ev['money_safety']['rupees_wrongly_refunded']:,.0f}",
         f"- Posted to the wrong student: ₹{ev['money_safety']['rupees_posted_to_wrong_student']:,.0f}",
         f"- Duplicates missed: ₹{ev['money_safety']['rupees_of_duplicates_missed']:,.0f}", "",
         "## Money found", "",
         f"- Recorded that the ERP had missed: ₹{summary['rupees_recorded_that_ledger_missed']:,.0f}",
         f"- Cleared from suspense (bank/QR money with no order id): ₹{summary['rupees_cleared_from_suspense']:,.0f}",
         f"- Duplicate or excess money found: ₹{summary['rupees_duplicate_or_excess_found']:,.0f}",
         f"- Parents debited with no receipt beyond the SLA: {summary['parents_debited_without_receipt_over_sla']}", "",
         "## Per action", "", "| Action | Support | Precision | Recall |", "|---|---|---|---|"]
    for a, v in ev["per_action"].items():
        L.append(f"| {a} | {v['support']} | {v['precision']} | {v['recall']} |")
    L += ["", "## By scenario", "", "| Scenario | Correct / Total |", "|---|---|"]
    for k, v in ev["by_scenario"].items():
        L.append(f"| {k} | {v['correct']}/{v['total']} |")
    L += ["", f"## Errors ({len(ev['errors'])})", ""]
    if not ev["errors"]:
        L.append("None on this dataset.")
    for e in ev["errors"]:
        L.append(f"- `{e['ref']}` {e['scenario']}: expected {e['expected']}, got {e['got']} "
                 f"(true {e['true_student']}, got {e['got_student']}, via {e['method']}: {e['evidence']})")
    L += ["", f"## Unresolved exceptions left for humans ({len(ev['unresolved_exceptions'])})", "",
          "| Ref | ₹ | Action | Status | Why |", "|---|---|---|---|---|"]
    for u in ev["unresolved_exceptions"]:
        L.append(f"| `{u['ref']}` | {u['amount']:,.0f} | {u['action']} | {u['status']} | {u['why'][:110]} |")
    return "\n".join(L) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--llm", action="store_true")
    ap.add_argument("--data", default=None)
    a = ap.parse_args()
    s = Settings()
    if a.data:
        s.data_dir = Path(a.data)
    s.db_path = ROOT / "runs" / "eval.db"
    store = Store(s.db_path)
    store.reset(keep_idempotency=False)
    out = run(s, store=store, use_llm=a.llm)
    truth = json.loads((s.data_dir / "ground_truth.json").read_text())
    ev = evaluate(out["cases"], truth)
    rep = ROOT / "reports"
    rep.mkdir(exist_ok=True)
    (rep / "eval_report.json").write_text(json.dumps({"summary": out["summary"], "evaluation": ev}, indent=1, default=str))
    (rep / "eval_report.md").write_text(to_markdown(out["summary"], ev))
    print(f"decision accuracy      {ev['decision_accuracy'] * 100:.1f}%  ({ev['receipts_scored']} receipts)")
    print(f"identification acc.    {(ev['identification_accuracy'] or 0) * 100:.1f}%")
    print(f"wrongly refunded       ₹{ev['money_safety']['rupees_wrongly_refunded']:,.0f}")
    print(f"posted to wrong student ₹{ev['money_safety']['rupees_posted_to_wrong_student']:,.0f}")
    print(f"throughput             {out['summary']['throughput_per_min']:,} receipts/min")
    print(f"errors                 {len(ev['errors'])}; unresolved for humans {len(ev['unresolved_exceptions'])}")
    print(f"report                 {rep / 'eval_report.md'}")


if __name__ == "__main__":
    main()
