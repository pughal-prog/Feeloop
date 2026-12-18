"""Load the source files and normalise every incoming rupee into a Receipt."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .models import Receipt

IST = timezone(timedelta(hours=5, minutes=30))
NARRATION_PATTERNS = [
    re.compile(r"^NEFT-[A-Z0-9]{11}-(?P<payer>[^-]+)-(?P<remark>.*)$"),
    re.compile(r"^IMPS/\d+/(?P<payer>[^/]+)/(?P<remark>.*)$"),
    re.compile(r"^UPI/\d+/(?P<payer>[^/]+)/(?P<remark>.*)$"),
]


@dataclass
class Dataset:
    students: dict
    demands: dict
    demands_by_student: dict
    orders: dict
    receipts: list
    ledger_refs: set
    ledger: list
    as_of: datetime


def parse_narration(narration: str) -> tuple[str, str]:
    for pat in NARRATION_PATTERNS:
        m = pat.match(narration.strip())
        if m:
            return m.group("payer").strip(), m.group("remark").strip()
    return "", narration


def _read(d: Path, name: str, default):
    p = d / f"{name}.json"
    return json.loads(p.read_text()) if p.exists() else default


def load_dataset(data_dir: str | Path) -> Dataset:
    d = Path(data_dir)
    students = {s["student_id"]: s for s in _read(d, "students", [])}
    demands = {x["demand_id"]: x for x in _read(d, "demands", [])}
    by_student: dict = {}
    for x in demands.values():
        by_student.setdefault(x["student_id"], []).append(x)
    orders = {o["id"]: o for o in _read(d, "orders", [])}
    meta = _read(d, "meta", {})
    as_of = datetime.fromisoformat(meta["as_of"]) if meta.get("as_of") else datetime.now(IST)

    receipts: list[Receipt] = []
    for p in _read(d, "razorpay_payments", []):
        receipts.append(razorpay_to_receipt(p))
    for b in _read(d, "bank_credits", []):
        payer, remark = parse_narration(b["narration"])
        receipts.append(Receipt(source="bank", ref=b["utr"], amount=float(b["amount"]),
                                at=datetime.fromisoformat(b["date"]), status="credited",
                                payer_name=payer, remark=remark, raw=b))
    for c in _read(d, "counter_receipts", []):
        receipts.append(Receipt(source="counter", ref=c["receipt_no"], amount=float(c["amount"]),
                                at=datetime.fromisoformat(c["date"]), status="credited",
                                student_hint=c["student_id"], demand_hint=c.get("demand_id"), raw=c))
    ledger = _read(d, "ledger", [])
    return Dataset(students, demands, by_student, orders, receipts,
                   {e["ref"] for e in ledger}, ledger, as_of)


def razorpay_to_receipt(p: dict) -> Receipt:
    notes = p.get("notes") or {}
    if isinstance(notes, list):  # Razorpay returns [] when empty
        notes = {}
    return Receipt(
        source="razorpay", ref=p["id"], amount=p["amount"] / 100.0,
        at=datetime.fromtimestamp(p["created_at"], IST), status=p["status"],
        order_id=p.get("order_id"), payer_name=str(notes.get("student_name", "")),
        remark=" ".join(str(v) for v in notes.values()) + " " + (p.get("description") or ""),
        contact=p.get("contact") or "", email=p.get("email") or "", vpa=p.get("vpa") or "",
        notes=notes, raw=p)
