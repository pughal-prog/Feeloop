"""Carry out decisions safely.

Every money action passes these gates, in order:
  1. kill switch (dry run) and stopping rule (too many errors this run -> halt)
  2. idempotency: the same action on the same payment is never executed twice, across runs
  3. live re-check with the gateway (status and refundable balance)
  4. limits: per-refund auto limit, total refund budget per run
  5. identity strength: money never leaves on a fuzzy or LLM match without a human
Transient gateway errors are retried with backoff; permanent errors fail the case and escalate it.
"""
from __future__ import annotations

import time

from . import messages as MSG
from . import models as M
from .gateway import GatewayError
from .models import Decision

DONE, NO_OP, PENDING, ESCALATED, FAILED, DRY, HALTED = (
    "DONE", "NO_OP", "PENDING_APPROVAL", "ESCALATED", "FAILED", "DRY_RUN", "HALTED")


class Executor:
    def __init__(self, gateway, store, policy, ds, run_id: str, dry_run: bool = False, backoff: float = 0.0):
        self.gw, self.store, self.p, self.ds = gateway, store, policy, ds
        self.run_id, self.dry_run, self.backoff = run_id, dry_run, backoff
        self.refunded_total = 0.0
        self.errors = 0
        self.halted = False

    # ---------------------------------------------------------------- helpers
    def _audit(self, ref, event, detail):
        self.store.audit(self.run_id, ref, event, detail)

    def _call(self, ref: str, op: str, fn, *args):
        for attempt in range(3):
            try:
                out = fn(*args)
                self._audit(ref, f"gateway.{op}", {"attempt": attempt + 1, "ok": True})
                return out
            except GatewayError as e:
                self._audit(ref, f"gateway.{op}", {"attempt": attempt + 1, "ok": False, "error": str(e),
                                                   "transient": e.transient})
                if not e.transient or attempt == 2:
                    raise
                time.sleep(self.backoff * (2 ** attempt))

    def _fail(self, d: Decision, err: str) -> dict:
        self.errors += 1
        if self.errors >= self.p.max_execution_errors_before_halt:
            self.halted = True
            self._audit(d.ref, "halt", {"reason": "error budget exhausted", "errors": self.errors})
        return {"status": FAILED, "detail": f"{err}. Escalated to accounts; nothing was changed."}

    def _parent(self, d: Decision):
        s = self.ds.students.get(d.student_id or "", {})
        return s.get("parent_phone", ""), s.get("name", ""), s

    def _notify(self, d: Decision, texts, kind: str, student_id: str | None = None):
        sid = student_id or d.student_id or ""
        phone = self.ds.students.get(sid, {}).get("parent_phone", "")
        en, ta = texts if isinstance(texts, tuple) else (texts, "")
        if phone:
            self.store.outbox(d.ref, "whatsapp", phone, en, ta, sid, kind)

    def _refund_gate(self, d: Decision, amount: float, approved: bool) -> str | None:
        """Return None if the refund may run now, else the reason it must wait."""
        ident = d.identification
        if d.source not in self.p.refundable_sources:
            return "source cannot be refunded through the gateway"
        if not approved:
            if ident is None or ident.method not in M.STRONG_METHODS:
                return f"payer identified by {ident.method if ident else 'nothing'}; a human must confirm first"
            if amount > self.p.auto_refund_limit_inr:
                return f"₹{amount:,.0f} is above the auto-refund limit of ₹{self.p.auto_refund_limit_inr:,.0f}"
            if self.refunded_total + amount > self.p.max_refund_total_per_run_inr:
                return "this run's refund budget is used up"
        return None

    def _refund(self, d: Decision, amount: float, approved: bool) -> dict:
        key = f"refund:{d.ref}:{amount:.2f}"
        prior = self.store.idem_get(key)
        if prior:
            return {"status": DONE, "detail": f"Already refunded earlier ({prior.get('id')}); not repeated.",
                    "idempotent_replay": True}
        wait = self._refund_gate(d, amount, approved)
        if wait:
            self._audit(d.ref, "guardrail.hold", {"amount": amount, "reason": wait})
            return {"status": PENDING, "detail": f"Refund of ₹{amount:,.0f} waiting for approval: {wait}."}
        live = self._call(d.ref, "fetch_payment", self.gw.fetch_payment, d.ref)
        refundable = (live["amount"] - live.get("amount_refunded", 0)) / 100
        if live["status"] not in ("captured", "refunded") or amount > refundable + 0.001:
            self._audit(d.ref, "guardrail.block", {"live_status": live["status"], "refundable": refundable})
            return {"status": ESCALATED, "detail": f"Live check failed: payment is {live['status']}, "
                                                    f"₹{refundable:,.0f} refundable. Sent to accounts."}
        rf = self._call(d.ref, "refund", self.gw.refund, d.ref, int(round(amount * 100)), key,
                        {"feeloop_run": self.run_id, "student_id": d.student_id, "demand_id": d.demand_id})
        self.store.idem_put(key, rf)
        self.refunded_total += amount
        return {"status": DONE, "detail": f"Refunded ₹{amount:,.0f} ({rf['id']})."}

    def _split(self, d: Decision, approved: bool) -> dict:
        parts = [{"name": self.ds.students[x["student_id"]]["name"], **x} for x in d.splits]
        first = d.splits[0]["student_id"] if d.splits else None
        if not approved:
            self._notify(d, MSG.split_confirm(d.amount, parts), "split_confirm", first)
            return {"status": PENDING, "detail": "Split proposed. Waiting for the parent or accounts to confirm."}
        if self.store.idem_get(f"split:{d.ref}"):
            return {"status": DONE, "detail": "Split already posted earlier; not repeated.", "idempotent_replay": True}
        for x in d.splits:
            self.store.post(d.ref, x["student_id"], x["demand_id"], x["amount"], "payment_split")
        self.store.idem_put(f"split:{d.ref}", d.splits)
        self._notify(d, MSG.split_done(d.amount, parts), "receipt", first)
        return {"status": DONE, "detail": "Posted: " + ", ".join(f"₹{x['amount']:,.0f} to {x['demand_id']}"
                                                                 for x in d.splits) + "."}

    # ---------------------------------------------------------------- main
    def execute(self, d: Decision, approved: bool = False) -> dict:
        a = d.action
        if a in (M.NO_ACTION, M.LET_AUTO_REFUND):
            return {"status": NO_OP, "detail": "Nothing to do." if a == M.NO_ACTION else
                    "Left uncaptured on purpose; Razorpay will auto-refund it."}
        if a == M.ESCALATE:
            return {"status": ESCALATED, "detail": "Added to the accounts review queue."}
        if a == M.SPLIT_SIBLINGS:
            return self._split(d, approved)
        if self.dry_run:
            return {"status": DRY, "detail": "Dry run: no changes made."}
        if self.halted:
            return {"status": HALTED, "detail": "Run halted after too many errors; left for a human."}

        _, sname, _ = self._parent(d)
        try:
            if a in (M.RECORD, M.RECORD_PARTIAL):
                self.store.post(d.ref, d.student_id, d.demand_id, d.applied, "payment")
                dem = self.ds.demands.get(d.demand_id)
                bal = dem["amount"] - d.applied if a == M.RECORD_PARTIAL and dem else 0
                self._notify(d, MSG.receipt(sname, d.applied, dem, d.ref, bal),
                             "balance_reminder" if bal else "receipt")
                return {"status": DONE, "detail": f"Recorded ₹{d.applied:,.0f} against {d.demand_id}."}

            if a == M.CAPTURE_AND_RECORD:
                key = f"capture:{d.ref}"
                if not self.store.idem_get(key):
                    live = self._call(d.ref, "fetch_payment", self.gw.fetch_payment, d.ref)
                    if live["status"] != "authorized":
                        return {"status": ESCALATED, "detail": f"Payment is now {live['status']}; sent to accounts."}
                    self._call(d.ref, "capture", self.gw.capture, d.ref, live["amount"])
                    self.store.idem_put(key, {"captured": True})
                self.store.post(d.ref, d.student_id, d.demand_id, d.applied, "payment")
                self._notify(d, MSG.receipt(sname, d.applied, self.ds.demands.get(d.demand_id), d.ref), "receipt")
                return {"status": DONE, "detail": f"Captured and recorded ₹{d.applied:,.0f}."}

            if a == M.ADJUST:
                nxt = d.carry_to
                self.store.post(d.ref, d.student_id, nxt, d.excess, "carry_forward")
                self._notify(d, MSG.duplicate_adjusted(sname, d.excess, self.ds.demands.get(nxt, {}).get("term", nxt)),
                             "duplicate_adjusted")
                return {"status": DONE, "detail": f"Carried ₹{d.excess:,.0f} forward to {nxt}."}

            if a == M.REFUND:
                res = self._refund(d, d.excess, approved)
                if res["status"] == DONE and not res.get("idempotent_replay"):
                    self._notify(d, MSG.refunded(sname, d.excess), "refund")
                return res

            if a in (M.RECORD_AND_ADJUST_EXCESS, M.RECORD_AND_REFUND_EXCESS, M.RECORD_AND_ESCALATE_EXCESS):
                self.store.post(d.ref, d.student_id, d.demand_id, d.applied, "payment")
                if a == M.RECORD_AND_ADJUST_EXCESS:
                    nxt = d.carry_to
                    self.store.post(d.ref, d.student_id, nxt, d.excess, "carry_forward")
                    self._notify(d, MSG.excess_adjusted(sname, d.amount, d.excess), "excess_adjusted")
                    return {"status": DONE, "detail": f"Recorded ₹{d.applied:,.0f}; carried ₹{d.excess:,.0f} forward."}
                if a == M.RECORD_AND_REFUND_EXCESS:
                    res = self._refund(d, d.excess, approved)
                    if res["status"] == DONE and not res.get("idempotent_replay"):
                        self._notify(d, MSG.refunded(sname, d.excess, "paid extra"), "refund")
                    res["detail"] = f"Recorded ₹{d.applied:,.0f}. " + res["detail"]
                    return res
                return {"status": ESCALATED, "detail": f"Recorded ₹{d.applied:,.0f}; excess ₹{d.excess:,.0f} "
                                                        "needs a manual bank refund."}
        except GatewayError as e:
            return self._fail(d, f"Gateway error: {e}")
        return {"status": ESCALATED, "detail": f"Unknown action {a}"}
