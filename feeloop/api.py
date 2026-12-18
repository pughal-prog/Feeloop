"""FeeLoop API and dashboard.

  uvicorn feeloop.api:app --port 8000      then open http://localhost:8000
"""
from __future__ import annotations

import csv
import hashlib
import hmac
import io
import json
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path

from fastapi import Body, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from . import agent
from . import models as M
from .config import ROOT, Policy, Settings
from .executor import Executor
from .gateway import build_gateway
from .identify import Identifier
from .loaders import IST, load_dataset, parse_narration
from .models import Decision, Identification, Receipt
from .store import Store

settings = Settings()
STATE = {"policy": Policy.load(), "store": Store(settings.db_path), "gateway": build_gateway(settings)}
STATIC = Path(__file__).parent / "static"
app = FastAPI(title="FeeLoop", version="1.0.0")
app.mount("/static", StaticFiles(directory=STATIC), name="static")

NEEDS_YOU = ("PENDING_APPROVAL", "ESCALATED", "FAILED", "HALTED")


def store() -> Store:
    return STATE["store"]


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


# ------------------------------------------------------------------ runs
@app.get("/api/summary")
def summary():
    s = store().last_run() or {}
    if s:
        cases = store().cases()
        s["live"] = {
            "waiting_approval": sum(1 for c in cases if c["execution"]["status"] == "PENDING_APPROVAL"),
            "with_accounts": sum(1 for c in cases if c["execution"]["status"] in ("ESCALATED", "FAILED", "HALTED")),
            "rupees_waiting_approval": sum(c["excess"] or c["amount"] for c in cases
                                           if c["execution"]["status"] == "PENDING_APPROVAL"),
        }
    return s


@app.get("/api/runs")
def runs():
    return [{k: r.get(k) for k in ("run_id", "ts", "receipts", "elapsed_sec", "by_execution_status",
                                   "rupees_recorded_that_ledger_missed", "rupees_duplicate_or_excess_found", "dry_run")}
            for r in store().runs()]


@app.post("/api/run")
def run_agent(dry_run: bool = False):
    s = Settings()
    s.dry_run = dry_run
    out = agent.run(s, STATE["policy"], store(), gateway=STATE["gateway"])
    out["summary"]["dry_run"] = dry_run
    store().save_run(out["run_id"], out["summary"])
    return out["summary"]


@app.post("/api/demo/reset")
def demo_reset():
    """Fresh synthetic college (seed 42), empty history. For demos."""
    sys.path.insert(0, str(ROOT / "scripts"))
    from generate_data import build, write_sample_statement
    data = build(260, 42, hard=True)
    for k, v in data.items():
        (settings.data_dir / f"{k}.json").write_text(json.dumps(v, indent=1))
    write_sample_statement(data, settings.data_dir)
    st = store()
    st.reset(keep_idempotency=False)
    with st._lock:
        st.db.execute("DELETE FROM runs")
        st.db.execute("DELETE FROM webhook_events")
        st.db.commit()
    STATE["gateway"] = build_gateway(settings)
    return {"status": "reset", "students": len(data["students"]), "receipts": len(data["ground_truth"])}


# ------------------------------------------------------------------ cases
def _filter(cases, view):
    st = lambda c: c["execution"]["status"]  # noqa: E731
    views = {
        "needs_you": lambda c: st(c) in NEEDS_YOU,
        "approvals": lambda c: st(c) == "PENDING_APPROVAL",
        "escalated": lambda c: st(c) in ("ESCALATED", "HALTED"),
        "failed": lambda c: st(c) == "FAILED",
        "fixed": lambda c: st(c) == "DONE",
        "no_action": lambda c: st(c) == "NO_OP",
    }
    f = views.get(view)
    return [c for c in cases if f(c)] if f else cases


@app.get("/api/cases")
def cases(view: str = "all", q: str = "", source: str = "", action: str = ""):
    out = _filter(store().cases(), view)
    if source:
        out = [c for c in out if c["source"] == source]
    if action:
        out = [c for c in out if c["action"] == action]
    if q:
        ql = q.lower()
        out = [c for c in out if ql in json.dumps(c).lower()]
    return out


@app.get("/api/cases/{ref}")
def case(ref: str):
    c = store().get_case(ref)
    if not c:
        raise HTTPException(404, "No payment with that reference")
    c["audit"] = store().audit_for(ref)
    c["messages"] = [m for m in outbox(limit=1000) if m["ref"] == ref]
    return c


def _decision_from_case(c: dict) -> Decision:
    i = c.get("identification") or {}
    ident = Identification(c.get("student_id"), i.get("confidence", 0), i.get("method", "none"),
                           i.get("evidence", ""), c.get("demand_id"), i.get("candidates", []))
    return Decision(c["ref"], c["source"], c["action"], c.get("student_id"), c.get("demand_id"), c["amount"],
                    c.get("applied", 0), c.get("excess", 0), c.get("carry_to"), c.get("reason", ""),
                    c.get("flags", []), ident, c.get("splits", []))


def _approve_one(ref: str, approver: str) -> dict:
    c = store().get_case(ref)
    if not c:
        raise HTTPException(404, "No payment with that reference")
    if c["execution"]["status"] != "PENDING_APPROVAL":
        raise HTTPException(409, f"This payment is {c['execution']['status']}, not waiting for approval")
    run_id = (store().last_run() or {}).get("run_id", "manual")
    store().audit(run_id, ref, "approval", {"by": approver})
    ex = Executor(STATE["gateway"], store(), STATE["policy"], load_dataset(settings.data_dir), run_id)
    res = ex.execute(_decision_from_case(c), approved=True)
    res["approved_by"] = approver
    store().audit(run_id, ref, "execution", res)
    c["execution"] = res
    store().save_case(run_id, c)
    return c


@app.post("/api/cases/{ref}/approve")
def approve(ref: str, approver: str = "Accounts"):
    return _approve_one(ref, approver)


@app.post("/api/approve-bulk")
def approve_bulk(payload: dict = Body(...)):
    done, failed = [], []
    for ref in payload.get("refs", []):
        try:
            done.append(_approve_one(ref, payload.get("approver", "Accounts"))["ref"])
        except HTTPException as e:
            failed.append({"ref": ref, "error": e.detail})
    return {"approved": done, "skipped": failed}


@app.post("/api/cases/{ref}/reject")
def reject(ref: str, approver: str = "Accounts", note: str = ""):
    c = store().get_case(ref)
    if not c:
        raise HTTPException(404, "No payment with that reference")
    run_id = (store().last_run() or {}).get("run_id", "manual")
    c["execution"] = {"status": "REJECTED", "detail": f"Rejected by {approver}. {note}".strip()}
    store().audit(run_id, ref, "rejection", {"by": approver, "note": note})
    store().save_case(run_id, c)
    return c


# ------------------------------------------------------------------ students
@app.get("/api/students")
def students(q: str = "", limit: int = 30):
    ds = load_dataset(settings.data_dir)
    ql = q.lower().strip()
    out = [s for s in ds.students.values()
           if not ql or ql in s["student_id"].lower() or ql in s["name"].lower() or ql in s["parent_name"].lower()]
    return [{k: s[k] for k in ("student_id", "name", "parent_name", "dept", "year")} for s in out[:limit]]


@app.get("/api/students/{sid}")
def student(sid: str):
    ds = load_dataset(settings.data_dir)
    s = ds.students.get(sid)
    if not s:
        raise HTTPException(404, "No student with that roll number")
    paid, credit = defaultdict(float), defaultdict(float)
    for e in ds.ledger:                                   # what the ERP already had
        if e["student_id"] == sid:
            paid[e["demand_id"]] += e["amount"]
    for p in store().postings(sid):                       # what FeeLoop added
        if p["kind"] == "carry_forward":
            credit[p["demand_id"]] += p["amount"]
        else:
            paid[p["demand_id"]] += p["amount"]
    demands = []
    for d in sorted(ds.demands_by_student.get(sid, []), key=lambda x: x["due_date"]):
        bal = d["amount"] - paid[d["demand_id"]] - credit[d["demand_id"]]
        demands.append(dict(d, paid=paid[d["demand_id"]], credit=credit[d["demand_id"]], balance=bal))
    related = [c for c in store().cases() if c.get("student_id") == sid
               or any(x["student_id"] == sid for x in c.get("splits") or [])]
    msgs = [m for m in outbox(limit=2000) if m.get("student_id") == sid]
    masked = s["parent_phone"][:-6] + "xxxx" + s["parent_phone"][-2:]
    return {"student": dict(s, parent_phone=masked), "demands": demands, "payments": related, "messages": msgs}


# ------------------------------------------------------------------ messages
@app.get("/api/outbox")
def outbox(limit: int = 100, kind: str = ""):
    rows = store().q(
        "SELECT ts, ref, channel, recipient, message, message_ta, student_id, kind FROM outbox ORDER BY id DESC LIMIT ?",
        (limit,))
    out = [dict(zip(["ts", "ref", "channel", "recipient", "message", "message_ta", "student_id", "kind"], r)) for r in rows]
    for m in out:
        m["recipient"] = (m["recipient"] or "")[:-6] + "xxxx" + (m["recipient"] or "")[-2:]
    return [m for m in out if not kind or m["kind"] == kind]


# ------------------------------------------------------------------ import
def _parse_date(s: str) -> datetime:
    s = s.strip()
    for fmt in ("%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d", "%d/%m/%y", "%d-%b-%Y", "%d %b %Y"):
        try:
            return datetime.strptime(s, fmt).replace(hour=12, tzinfo=IST)
        except ValueError:
            continue
    raise ValueError(f"Unrecognised date '{s}'")


def _parse_statement(text: str) -> tuple[list, list]:
    reader = csv.DictReader(io.StringIO(text.strip()))
    if not reader.fieldnames:
        raise HTTPException(400, "The file is empty")
    cols = {c.lower().strip(): c for c in reader.fieldnames}
    pick = lambda *names: next((cols[n] for n in names if n in cols), None)  # noqa: E731
    c_date = pick("txn date", "date", "transaction date", "value date")
    c_desc = pick("description", "narration", "particulars", "remarks")
    c_credit = pick("credit", "deposit", "deposits", "credit amount", "amount")
    c_ref = pick("ref no", "utr", "reference", "chq/ref no", "ref no./cheque no.")
    if not (c_date and c_desc and c_credit):
        raise HTTPException(400, "Need columns for date, description and credit. Found: " + ", ".join(reader.fieldnames))
    rows, skipped = [], []
    for i, row in enumerate(reader, start=2):
        amt_txt = (row.get(c_credit) or "").replace(",", "").strip()
        if not amt_txt or float(amt_txt) <= 0:
            skipped.append({"line": i, "why": "not a credit", "text": row.get(c_desc, "")})
            continue
        try:
            when = _parse_date(row[c_date])
        except ValueError as e:
            skipped.append({"line": i, "why": str(e), "text": row.get(c_desc, "")})
            continue
        narr = row[c_desc].strip()
        ref = (row.get(c_ref) or "").strip() if c_ref else ""
        ref = ref or "IMP" + hashlib.sha1(f"{when}{narr}{amt_txt}".encode()).hexdigest()[:10].upper()
        rows.append({"utr": ref, "date": when.isoformat(), "amount": float(amt_txt), "narration": narr,
                     "rail": narr.split("-")[0].split("/")[0][:4], "imported": True})
    return rows, skipped


@app.post("/api/import/bank")
def import_bank(payload: dict = Body(...)):
    rows, skipped = _parse_statement(payload.get("csv", ""))
    ds = load_dataset(settings.data_dir)
    ident = Identifier(ds, STATE["policy"])
    existing = {r.ref for r in ds.receipts}
    preview = []
    for b in rows:
        payer, remark = parse_narration(b["narration"])
        r = Receipt("bank", b["utr"], b["amount"], datetime.fromisoformat(b["date"]), "credited",
                    payer_name=payer, remark=remark)
        i = ident.identify(r)
        preview.append(dict(b, payer=payer, remark=remark, already_imported=b["utr"] in existing,
                            likely_student=i.student_id, method=i.method, confidence=round(i.confidence, 2)))
    if payload.get("commit"):
        path = settings.data_dir / "bank_credits.json"
        current = json.loads(path.read_text()) if path.exists() else []
        new = [b for b in rows if b["utr"] not in existing]
        path.write_text(json.dumps(current + new, indent=1))
        return {"added": len(new), "skipped": skipped, "rows": preview}
    return {"rows": preview, "skipped": skipped}


@app.get("/api/import/sample")
def import_sample():
    p = settings.data_dir / "sample_bank_statement.csv"
    if not p.exists():
        raise HTTPException(404, "No sample statement. Reset the demo data first.")
    return Response(p.read_text(), media_type="text/csv")


# ------------------------------------------------------------------ exports
CLEARING = {"razorpay": "Razorpay Clearing A/c", "bank": "Fee Collection Bank A/c", "counter": "Cash / DD at Counter A/c"}


@app.get("/api/export/journal.csv")
def export_journal():
    """Tally-ready voucher lines for everything FeeLoop executed in the last run."""
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["Date", "Voucher Type", "Debit Ledger", "Credit Ledger", "Amount", "Student", "Reference", "Narration"])
    for c in store().cases():
        if c["execution"]["status"] != "DONE":
            continue
        date = c["at"][:10]
        dr = CLEARING.get(c["source"], "Suspense A/c")
        a, sid = c["action"], c.get("student_id") or ""
        if a in (M.RECORD, M.RECORD_PARTIAL, M.CAPTURE_AND_RECORD, M.RECORD_AND_ADJUST_EXCESS,
                 M.RECORD_AND_REFUND_EXCESS, M.RECORD_AND_ESCALATE_EXCESS):
            w.writerow([date, "Receipt", dr, f"Student Fees - {sid}", f"{c['applied']:.2f}", sid, c["ref"], c["demand_id"]])
        if a in (M.ADJUST, M.RECORD_AND_ADJUST_EXCESS):
            w.writerow([date, "Receipt", dr, f"Fee Advance - {sid}", f"{c['excess']:.2f}", sid, c["ref"],
                        f"Carried to {c.get('carry_to')}"])
        if a in (M.REFUND, M.RECORD_AND_REFUND_EXCESS):
            w.writerow([date, "Payment", f"Fee Refund - {sid}", CLEARING["razorpay"], f"{c['excess']:.2f}", sid,
                        c["ref"], c["execution"]["detail"]])
        if a == M.SPLIT_SIBLINGS:
            for x in c.get("splits") or []:
                w.writerow([date, "Receipt", dr, f"Student Fees - {x['student_id']}", f"{x['amount']:.2f}",
                            x["student_id"], c["ref"], f"Sibling split {x['demand_id']}"])
    return Response(buf.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": "attachment; filename=feeloop_journal.csv"})


@app.get("/api/export/payments.csv")
def export_payments(view: str = "all"):
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["Date", "Source", "Reference", "Paid by", "Student", "Fee demand", "Amount", "Decision", "Status", "Reason"])
    for c in _filter(store().cases(), view):
        w.writerow([c["at"][:10], c["source"], c["ref"], c.get("payer", ""), c.get("student_id") or "",
                    c.get("demand_id") or "", f"{c['amount']:.2f}", c["action"], c["execution"]["status"], c["reason"]])
    return Response(buf.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": f"attachment; filename=feeloop_payments_{view}.csv"})


# ------------------------------------------------------------------ policy, audit, accuracy
@app.get("/api/policy")
def get_policy():
    return STATE["policy"].__dict__


@app.put("/api/policy")
def put_policy(payload: dict = Body(...)):
    p = STATE["policy"]
    limits = {"auto_refund_limit_inr": (0, 10_000_000), "max_refund_total_per_run_inr": (0, 100_000_000),
              "min_identification_confidence": (0.5, 1.0), "min_identification_margin": (0.0, 0.5),
              "amount_tolerance_inr": (0, 1000), "debit_confirmation_sla_days": (1, 30),
              "max_execution_errors_before_halt": (1, 100)}
    for k, v in payload.items():
        if k == "institution":
            p.institution = str(v)[:120]
        elif k in limits:
            lo, hi = limits[k]
            v = float(v)
            if not lo <= v <= hi:
                raise HTTPException(400, f"{k} must be between {lo} and {hi}")
            setattr(p, k, int(v) if k in ("debit_confirmation_sla_days", "max_execution_errors_before_halt") else v)
    (ROOT / "policy.json").write_text(json.dumps(p.__dict__, indent=2))
    return p.__dict__


@app.get("/api/audit")
def audit(limit: int = 200):
    return store().recent_audit(limit)


@app.get("/api/accuracy")
def accuracy():
    rep = ROOT / "reports"
    read = lambda n: json.loads((rep / n).read_text()) if (rep / n).exists() else None  # noqa: E731
    main, held, bench = read("eval_report.json"), read("eval_report_heldout.json"), read("benchmark.json")
    trim = lambda r: r and {"summary": {k: r["summary"].get(k) for k in ("receipts", "throughput_per_min")},  # noqa: E731
                            "evaluation": {k: v for k, v in r["evaluation"].items() if k != "unresolved_exceptions"}}
    return {"main": trim(main), "heldout": trim(held), "benchmark": bench}


@app.post("/api/accuracy/run")
def accuracy_run():
    sys.path.insert(0, str(ROOT / "scripts"))
    from evaluate import evaluate, to_markdown
    s = Settings()
    s.db_path = ROOT / "runs" / "eval.db"
    st = Store(s.db_path)
    st.reset(keep_idempotency=False)
    out = agent.run(s, STATE["policy"], st, use_llm=False)
    truth_path = s.data_dir / "ground_truth.json"
    if not truth_path.exists():
        raise HTTPException(400, "No ground truth for the current data")
    ev = evaluate(out["cases"], json.loads(truth_path.read_text()))
    (ROOT / "reports").mkdir(exist_ok=True)
    (ROOT / "reports" / "eval_report.json").write_text(json.dumps({"summary": out["summary"], "evaluation": ev},
                                                                  indent=1, default=str))
    (ROOT / "reports" / "eval_report.md").write_text(to_markdown(out["summary"], ev))
    return accuracy()


# ------------------------------------------------------------------ webhook
def verify_signature(raw: bytes, signature: str, secret: str) -> bool:
    expected = hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature or "")


@app.post("/webhooks/razorpay")
async def razorpay_webhook(request: Request):
    """The normal path. FeeLoop's batch run is the safety net for anything this misses."""
    raw = await request.body()
    if not verify_signature(raw, request.headers.get("X-Razorpay-Signature", ""), settings.razorpay_webhook_secret):
        raise HTTPException(400, "Invalid signature")
    event_id = request.headers.get("X-Razorpay-Event-Id") or hashlib.sha256(raw).hexdigest()
    if store().webhook_seen(event_id):
        return JSONResponse({"status": "duplicate ignored"})
    body = json.loads(raw)
    store().webhook_save(event_id, body.get("event", ""), body)
    if body.get("event") in ("payment.captured", "order.paid"):
        p = body["payload"]["payment"]["entity"]
        ds = load_dataset(settings.data_dir)
        order = ds.orders.get(p.get("order_id") or "")
        if order:
            n = order.get("notes", {})
            store().post(p["id"], n.get("student_id"), n.get("demand_id"), p["amount"] / 100, "payment_webhook")
    return JSONResponse({"status": "ok"})
