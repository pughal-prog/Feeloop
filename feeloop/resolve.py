"""Decide what to do with each identified payment, demand by demand.

The core idea: for every fee demand, replay all payments that hit it in time order.
The first money to arrive pays the demand; anything after that is a duplicate or an excess.
This catches cases no single system sees: cash at the counter on Monday, then an online
payment for the same fee on Thursday.
"""
from __future__ import annotations

from collections import defaultdict

from . import models as M
from .loaders import Dataset
from .models import Decision, Identification, Receipt


class Resolver:
    def __init__(self, ds: Dataset, policy):
        self.ds, self.p = ds, policy

    def _future_due(self, sid: str, demand: dict) -> dict | None:
        later = [d for d in self.ds.demands_by_student.get(sid, [])
                 if d["due_date"] > demand["due_date"] and d["fee_head"] == demand["fee_head"]]
        if not later:
            later = [d for d in self.ds.demands_by_student.get(sid, []) if d["due_date"] > demand["due_date"]]
        return sorted(later, key=lambda d: d["due_date"])[0] if later else None

    def _pick_demand(self, sid: str, r: Receipt) -> dict | None:
        dem = sorted(self.ds.demands_by_student.get(sid, []), key=lambda d: d["due_date"])
        if not dem:
            return None
        earliest = dem[0]["due_date"]
        current = [d for d in dem if d["due_date"] == earliest]
        # Money with no fee reference goes to fees that are still open, never to a fee that was already
        # paid through its own order or counter entry (that would turn a genuine payment into a "duplicate").
        still_open = [d for d in current if d["demand_id"] not in self._covered]
        current = still_open or current
        tol = self.p.amount_tolerance_inr
        if "HOSTEL" in r.remark.upper():
            h = [d for d in current if d["fee_head"] == "HOSTEL"]
            if h:
                return h[0]
        exact = [d for d in current if abs(d["amount"] - r.amount) <= tol]
        if exact:
            return exact[0]
        tuition = [d for d in current if d["fee_head"] == "TUITION"]
        return (tuition or current)[0]

    def resolve(self, receipts: list[Receipt], idents: dict[str, Identification]) -> list[Decision]:
        decisions: dict[str, Decision] = {}
        per_demand: dict[str, list[Receipt]] = defaultdict(list)
        paid_direct: dict[str, float] = defaultdict(float)
        for r in receipts:
            ident = idents[r.ref]
            if ident.demand_id and ident.method in ("order_id", "counter_receipt") and r.status in ("captured", "credited"):
                paid_direct[ident.demand_id] += r.amount
        self._covered = {did for did, amt in paid_direct.items()
                         if did in self.ds.demands and amt >= self.ds.demands[did]["amount"] - self.p.amount_tolerance_inr}

        for r in receipts:
            ident = idents[r.ref]
            if ident.method == "sibling_split":
                splits = []
                for sp in ident.splits:
                    dem = sorted(self.ds.demands_by_student[sp["student_id"]], key=lambda d: d["due_date"])[0]
                    splits.append({"student_id": sp["student_id"], "demand_id": dem["demand_id"], "amount": sp["amount"]})
                decisions[r.ref] = Decision(
                    r.ref, r.source, M.SPLIT_SIBLINGS, None, None, r.amount, applied=r.amount,
                    reason=("One transfer pays for siblings. Proposed split: " +
                            ", ".join(f"₹{x['amount']:,.0f} to {x['demand_id']}" for x in splits) +
                            ". Waiting for the parent or accounts to confirm before posting."),
                    identification=ident, flags=["SIBLINGS"], splits=splits)
                continue
            if ident.student_id is None:
                decisions[r.ref] = Decision(r.ref, r.source, M.ESCALATE, None, None, r.amount,
                                            reason="Could not identify the payer with enough confidence. "
                                                   + ident.evidence, identification=ident,
                                            flags=["UNIDENTIFIED"])
                continue
            demand = self.ds.demands.get(ident.demand_id) if ident.demand_id else self._pick_demand(ident.student_id, r)
            if demand is None:
                decisions[r.ref] = Decision(r.ref, r.source, M.ESCALATE, ident.student_id, None, r.amount,
                                            reason="Student identified but has no fee demand on record.",
                                            identification=ident, flags=["NO_DEMAND"])
                continue
            per_demand[demand["demand_id"]].append(r)

        # Strong evidence beats soft evidence. If a payment identified only by name lands on a demand that
        # also has a payment identified by order id / roll no / counter entry, do not let the soft one pay
        # the demand (it could turn a genuine payment into a "duplicate"). Send it to a human instead.
        for did, rs in list(per_demand.items()):
            live = [r for r in rs if r.status != "failed"]
            soft = [r for r in live if idents[r.ref].method in ("fuzzy_name", "llm_tiebreak")]
            if soft and len(soft) < len(live):
                for r in soft:
                    decisions[r.ref] = Decision(
                        r.ref, r.source, M.ESCALATE, idents[r.ref].student_id, did, r.amount,
                        reason=(f"Matched by name to {idents[r.ref].student_id}, but {did} already has a payment "
                                "identified by stronger evidence. Not posting it to avoid booking money to the "
                                "wrong student. Please check who sent it."),
                        identification=idents[r.ref], flags=["CONFLICTS_WITH_STRONG_PAYMENT"])
                per_demand[did] = [r for r in rs if r not in soft]

        tol = self.p.amount_tolerance_inr
        for did, rs in per_demand.items():
            demand = self.ds.demands[did]
            sid = demand["student_id"]
            applied = 0.0
            for r in sorted(rs, key=lambda x: x.at):
                ident = idents[r.ref]
                in_ledger = r.ref in self.ds.ledger_refs
                remaining = demand["amount"] - applied
                future = self._future_due(sid, demand)
                refundable = r.source in self.p.refundable_sources
                d = Decision(r.ref, r.source, M.NO_ACTION, sid, did, r.amount, identification=ident)

                if r.status == "failed":
                    d.reason = "Payment failed at the bank; no money was collected."
                elif r.status == "authorized":
                    if remaining <= tol:
                        d.action = M.LET_AUTO_REFUND
                        d.excess = r.amount
                        d.reason = (f"Late-authorised payment, but {did} is already paid. Not capturing it, "
                                    "so Razorpay auto-refunds it and no gateway fee is charged.")
                    else:
                        d.action, d.applied = M.CAPTURE_AND_RECORD, r.amount
                        applied += r.amount
                        d.reason = f"Late-authorised payment and {did} is still unpaid: capture and record it."
                elif remaining <= tol:
                    d.excess = r.amount
                    paid_by = ", ".join(x.ref for x in sorted(rs, key=lambda x: x.at) if x.at < r.at
                                        and x.status in ("captured", "credited"))
                    if future:
                        d.action, d.carry_to = M.ADJUST, future["demand_id"]
                        d.reason = (f"Duplicate: {did} was already paid by {paid_by}. Carry ₹{r.amount:,.0f} "
                                    f"to the next due {future['demand_id']} and inform the parent.")
                    elif refundable:
                        d.action = M.REFUND
                        d.reason = (f"Duplicate: {did} was already paid by {paid_by} and the student has no "
                                    f"future dues. Refund ₹{r.amount:,.0f} to the original payment method.")
                    else:
                        d.action = M.ESCALATE
                        d.flags.append("MANUAL_BANK_REFUND")
                        d.reason = (f"Duplicate {r.source} payment and no future dues; it cannot be refunded "
                                    "through Razorpay, so accounts must refund it by bank transfer.")
                elif r.amount > remaining + tol:
                    d.applied, d.excess = remaining, r.amount - remaining
                    applied += remaining
                    if future:
                        d.action, d.carry_to = M.RECORD_AND_ADJUST_EXCESS, future["demand_id"]
                        d.reason = (f"Overpaid by ₹{d.excess:,.0f}. Record ₹{remaining:,.0f} against {did} and "
                                    f"carry the excess to {future['demand_id']}.")
                    elif refundable:
                        d.action = M.RECORD_AND_REFUND_EXCESS
                        d.reason = f"Overpaid by ₹{d.excess:,.0f} and no future dues: refund the excess."
                    else:
                        d.action = M.RECORD_AND_ESCALATE_EXCESS
                        d.flags.append("MANUAL_BANK_REFUND")
                        d.reason = f"Overpaid by ₹{d.excess:,.0f} via {r.source}; excess needs a manual refund."
                elif r.amount < remaining - tol:
                    d.applied = r.amount
                    applied += r.amount
                    if in_ledger:
                        d.reason = "Part payment, already recorded."
                    else:
                        d.action = M.RECORD_PARTIAL
                        d.reason = (f"Part payment: record ₹{r.amount:,.0f}; ₹{remaining - r.amount:,.0f} "
                                    f"is still due on {did}. Send the parent a balance reminder.")
                else:
                    d.applied = r.amount
                    applied += r.amount
                    if in_ledger:
                        d.reason = "Payment matches the due and is already recorded."
                    else:
                        d.action = M.RECORD
                        d.reason = (f"Money received ({ident.method.replace('_', ' ')}) but missing from the "
                                    f"fee ledger. Record it against {did} and issue a receipt.")

                if r.source == "razorpay" and r.status == "captured" and not in_ledger \
                        and d.action in (M.RECORD, M.RECORD_PARTIAL):
                    age = (self.ds.as_of - r.at).days
                    if age >= self.p.debit_confirmation_sla_days:
                        d.flags.append(f"PARENT_DEBITED_{age}_DAYS_NO_RECEIPT")
                if ident.method in ("fuzzy_name", "llm_tiebreak"):
                    d.flags.append("SOFT_IDENTIFICATION")
                decisions[r.ref] = d

        return [decisions[r.ref] for r in receipts]
