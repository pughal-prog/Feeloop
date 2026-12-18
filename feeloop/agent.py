"""FeeLoop agent: one run = load -> identify -> decide -> execute -> report."""
from __future__ import annotations

import time
import uuid
from collections import Counter, defaultdict

from . import models as M
from .config import Policy, Settings
from .executor import Executor
from .gateway import MockGateway, build_gateway
from .identify import Identifier
from .llm import build_llm
from .loaders import load_dataset
from .resolve import Resolver
from .store import Store


def run(settings: Settings | None = None, policy: Policy | None = None, store: Store | None = None,
        gateway=None, use_llm: bool = True, inject_failures: bool = True, fresh: bool = True) -> dict:
    settings = settings or Settings()
    policy = policy or Policy.load()
    store = store or Store(settings.db_path)
    if fresh:
        store.reset(keep_idempotency=True)
    gateway = gateway or build_gateway(settings)
    llm = build_llm(settings) if use_llm else None
    run_id = "run_" + uuid.uuid4().hex[:10]

    t0 = time.perf_counter()
    ds = load_dataset(settings.data_dir)
    ident = Identifier(ds, policy, llm)
    idents = {r.ref: ident.identify(r) for r in ds.receipts}
    decisions = Resolver(ds, policy).resolve(ds.receipts, idents)
    t_decide = time.perf_counter() - t0

    if inject_failures and isinstance(gateway, MockGateway):
        # Demonstrate graceful failure: one refund hits a transient timeout (retried and succeeds),
        # one capture hits a permanent error (case fails safely and is escalated).
        refunds = [d.ref for d in decisions if d.action in M.MONEY_OUT and d.source == "razorpay"]
        captures = [d.ref for d in decisions if d.action == M.CAPTURE_AND_RECORD]
        if refunds:
            gateway.inject_failure(sorted(refunds)[0], "transient", 1)
        if captures:
            gateway.inject_failure(sorted(captures)[0], "permanent")

    ex = Executor(gateway, store, policy, ds, run_id, dry_run=settings.dry_run)
    cases = []
    for r, d in zip(ds.receipts, decisions):
        store.audit(run_id, d.ref, "decision", {"action": d.action, "reason": d.reason, "flags": d.flags,
                                                 "identification": d.identification.__dict__ if d.identification else None})
        res = ex.execute(d)
        store.audit(run_id, d.ref, "execution", res)
        case = case_dict(r, d, res, ds)
        store.save_case(run_id, case)
        cases.append(case)
    elapsed = time.perf_counter() - t0

    summary = summarise(cases, elapsed, t_decide, gateway, llm, policy)
    summary["run_id"] = run_id
    store.save_run(run_id, summary)
    return {"run_id": run_id, "summary": summary, "cases": cases}


def case_dict(r, d: M.Decision, res: dict, ds) -> dict:
    ident = d.identification
    stu = ds.students.get(d.student_id or "", {})
    return {
        "ref": r.ref, "source": r.source, "status_at_gateway": r.status, "amount": r.amount,
        "at": r.at.isoformat(), "payer": r.payer_name, "remark": r.remark.strip()[:120],
        "student_id": d.student_id, "student_name": stu.get("name"), "demand_id": d.demand_id,
        "action": d.action, "applied": d.applied, "excess": d.excess, "carry_to": d.carry_to, "splits": d.splits,
        "reason": d.reason, "flags": d.flags,
        "identification": {"method": ident.method, "confidence": round(ident.confidence, 3),
                           "evidence": ident.evidence, "candidates": ident.candidates} if ident else None,
        "execution": res,
    }


def summarise(cases, elapsed, t_decide, gateway, llm, policy) -> dict:
    by_action = Counter(c["action"] for c in cases)
    rupees = defaultdict(float)
    for c in cases:
        rupees[c["action"]] += c["amount"]
    by_status = Counter(c["execution"]["status"] for c in cases)
    suspense_cleared = sum(c["applied"] for c in cases if c["action"] in (M.RECORD, M.RECORD_PARTIAL,
                           M.RECORD_AND_ADJUST_EXCESS, M.RECORD_AND_REFUND_EXCESS, M.RECORD_AND_ESCALATE_EXCESS)
                           and c["identification"]["method"] not in ("order_id", "counter_receipt"))
    unrecorded = sum(c["applied"] for c in cases if c["action"] in (M.RECORD, M.RECORD_PARTIAL, M.CAPTURE_AND_RECORD,
                     M.RECORD_AND_ADJUST_EXCESS, M.RECORD_AND_REFUND_EXCESS, M.RECORD_AND_ESCALATE_EXCESS))
    dup = sum(c["excess"] for c in cases if c["action"] in (M.ADJUST, M.REFUND, M.RECORD_AND_ADJUST_EXCESS,
              M.RECORD_AND_REFUND_EXCESS, M.RECORD_AND_ESCALATE_EXCESS, M.LET_AUTO_REFUND))
    refunded = sum(c["excess"] for c in cases if c["action"] in M.MONEY_OUT and c["execution"]["status"] == "DONE")
    pending = [c for c in cases if c["execution"]["status"] == "PENDING_APPROVAL"]
    sla = [c for c in cases if any(f.startswith("PARENT_DEBITED") for f in c["flags"])]
    return {
        "receipts": len(cases), "elapsed_sec": round(elapsed, 3), "decide_sec": round(t_decide, 3),
        "throughput_per_min": round(len(cases) / elapsed * 60) if elapsed else None,
        "by_action": dict(by_action), "rupees_by_action": {k: round(v, 2) for k, v in rupees.items()},
        "by_execution_status": dict(by_status),
        "rupees_recorded_that_ledger_missed": round(unrecorded, 2),
        "rupees_cleared_from_suspense": round(suspense_cleared, 2),
        "rupees_duplicate_or_excess_found": round(dup, 2),
        "rupees_refunded": round(refunded, 2),
        "refunds_pending_approval": len(pending),
        "rupees_pending_approval": round(sum(c["excess"] for c in pending), 2),
        "escalations": by_status.get("ESCALATED", 0) + by_status.get("FAILED", 0),
        "parents_debited_without_receipt_over_sla": len(sla),
        "gateway": getattr(gateway, "name", "?"), "gateway_calls": getattr(gateway, "calls", None),
        "llm": {"enabled": llm is not None, "calls": getattr(llm, "calls", 0), "failures": getattr(llm, "failures", 0)},
        "policy": policy.__dict__,
    }
