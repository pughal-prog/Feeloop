import json
import sys
from datetime import datetime
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from evaluate import evaluate  # noqa: E402
from generate_data import IST, build  # noqa: E402
from feeloop import models as M  # noqa: E402
from feeloop.agent import run  # noqa: E402
from feeloop.config import Policy, Settings  # noqa: E402
from feeloop.executor import Executor  # noqa: E402
from feeloop.gateway import MockGateway, RazorpayGateway  # noqa: E402
from feeloop.identify import Identifier  # noqa: E402
from feeloop.loaders import Dataset  # noqa: E402
from feeloop.models import Decision, Identification, Receipt  # noqa: E402
from feeloop.store import Store  # noqa: E402


def _write(tmp, data):
    for k, v in data.items():
        (tmp / f"{k}.json").write_text(json.dumps(v))


@pytest.fixture
def run_on(tmp_path):
    def go(seed, hard=False, dry=False):
        data = build(200, seed, hard)
        _write(tmp_path, data)
        s = Settings()
        s.data_dir, s.db_path, s.dry_run = tmp_path, tmp_path / "t.db", dry
        store = Store(s.db_path)
        out = run(s, Policy.load(ROOT / "policy.json"), store, use_llm=False)
        return data, out, store
    return go


def test_money_safety_on_unseen_messy_data(run_on):
    data, out, _ = run_on(seed=2024, hard=True)
    ev = evaluate(out["cases"], data["ground_truth"])
    assert ev["money_safety"]["rupees_wrongly_refunded"] == 0
    assert ev["money_safety"]["rupees_posted_to_wrong_student"] == 0
    assert ev["decision_accuracy"] >= 0.97


def test_dry_run_changes_nothing(run_on):
    _, out, store = run_on(seed=5, dry=True)
    assert store.db.execute("SELECT COUNT(*) FROM ledger_postings").fetchone()[0] == 0
    assert "DONE" not in out["summary"]["by_execution_status"]


def _tiny_dataset():
    students = {
        "23AD001": {"student_id": "23AD001", "name": "Karthik Suresh", "parent_name": "Suresh Gopal",
                    "parent_phone": "+919000000001", "parent_email": "s@x.com"},
        "23AD010": {"student_id": "23AD010", "name": "Divya Raja", "parent_name": "Raja Ponnusamy",
                    "parent_phone": "+919000000002", "parent_email": "r@x.com"},
    }
    demands = {f"D-{k}": {"demand_id": f"D-{k}", "student_id": k, "fee_head": "TUITION", "term": "T",
                          "amount": 90000, "due_date": "2026-12-20"} for k in students}
    by = {d["student_id"]: [d] for d in demands.values()}
    return Dataset(students, demands, by, {}, [], set(), [], datetime(2026, 12, 18, tzinfo=IST))


def test_mistyped_roll_number_does_not_steal_another_students_payment():
    ds = _tiny_dataset()
    r = Receipt("bank", "UTR1", 90000, datetime(2026, 12, 10, tzinfo=IST), "credited",
                payer_name="RAJA PONNUSAMY", remark="FEES 23AD001")
    ident = Identifier(ds, Policy.load(ROOT / "policy.json")).identify(r)
    assert ident.student_id == "23AD010"
    assert "ignored roll number 23AD001" in ident.evidence


def test_refund_guardrails_and_idempotency(tmp_path):
    payments = [{"id": "pay_A", "amount": 3000000, "status": "captured", "amount_refunded": 0}]
    (tmp_path / "p.json").write_text(json.dumps(payments))
    gw = MockGateway(tmp_path / "p.json")
    store, pol, ds = Store(tmp_path / "s.db"), Policy.load(ROOT / "policy.json"), _tiny_dataset()
    ex = Executor(gw, store, pol, ds, "run_t")

    soft = Decision("pay_A", "razorpay", M.REFUND, "23AD001", "D-23AD001", 30000, excess=30000,
                    identification=Identification("23AD001", 0.9, "fuzzy_name", "name match"))
    assert ex.execute(soft)["status"] == "PENDING_APPROVAL"   # fuzzy match never refunds on its own

    strong = Decision("pay_A", "razorpay", M.REFUND, "23AD001", "D-23AD001", 30000, excess=30000,
                      identification=Identification("23AD001", 1.0, "order_id", "order"))
    assert ex.execute(strong)["status"] == "DONE"
    again = ex.execute(strong)
    assert again.get("idempotent_replay") is True              # never refunded twice
    assert len(gw.refunds) == 1


def test_transient_gateway_error_is_retried_and_permanent_error_fails_safely(tmp_path):
    payments = [{"id": "pay_B", "amount": 100000, "status": "captured", "amount_refunded": 0},
                {"id": "pay_C", "amount": 100000, "status": "authorized", "amount_refunded": 0}]
    (tmp_path / "p.json").write_text(json.dumps(payments))
    gw = MockGateway(tmp_path / "p.json")
    gw.inject_failure("pay_B", "transient", 1)
    gw.inject_failure("pay_C", "permanent")
    ex = Executor(gw, Store(tmp_path / "s.db"), Policy.load(ROOT / "policy.json"), _tiny_dataset(), "run_t")
    idt = Identification("23AD001", 1.0, "order_id", "order")
    ok = ex.execute(Decision("pay_B", "razorpay", M.REFUND, "23AD001", "D-23AD001", 1000, excess=1000, identification=idt))
    assert ok["status"] == "DONE"
    bad = ex.execute(Decision("pay_C", "razorpay", M.CAPTURE_AND_RECORD, "23AD001", "D-23AD001", 1000,
                              applied=1000, identification=idt))
    assert bad["status"] == "FAILED"
    assert gw.payments["pay_C"]["status"] == "authorized"     # nothing changed


def test_live_keys_are_refused():
    with pytest.raises(ValueError):
        RazorpayGateway("rzp_live_abc", "secret")


def test_webhook_signature():
    import hashlib
    import hmac
    from feeloop.api import verify_signature
    body = b'{"event":"payment.captured"}'
    sig = hmac.new(b"k", body, hashlib.sha256).hexdigest()
    assert verify_signature(body, sig, "k")
    assert not verify_signature(body, "bad", "k")


# ---------------------------------------------------------------- features added in v1.0
def test_squashed_upi_initials_are_not_enough():
    from feeloop.identify import name_similarity
    assert name_similarity("RMARIMUTHU", "Raja Marimuthu") <= 0.75
    assert name_similarity("M DURAI", "Mani Durai") <= 0.75
    assert name_similarity("RAJAMARIMUTHU", "Raja Marimuthu") > 0.95


def test_sibling_transfer_is_split_only_after_confirmation(run_on):
    data, out, store = run_on(seed=9010, hard=True)
    splits = [c for c in out["cases"] if c["action"] == M.SPLIT_SIBLINGS]
    assert splits, "dataset should contain sibling transfers"
    assert all(c["execution"]["status"] == "PENDING_APPROVAL" for c in splits)
    assert all(sum(x["amount"] for x in c["splits"]) == c["amount"] for c in splits)
    posted = store.q("SELECT COUNT(*) FROM ledger_postings WHERE kind='payment_split'")[0][0]
    assert posted == 0                                          # nothing posted before confirmation


def test_unreferenced_money_never_lands_on_a_fee_already_paid_by_its_own_order():
    ds = _tiny_dataset()
    sid = "23AD001"
    ds.demands["D-H"] = {"demand_id": "D-H", "student_id": sid, "fee_head": "HOSTEL", "term": "T", "amount": 45000, "due_date": "2026-12-20"}
    ds.demands["D-23AD001"]["amount"] = 65000
    ds.demands_by_student[sid] = [ds.demands["D-23AD001"], ds.demands["D-H"]]
    from feeloop.resolve import Resolver
    pol = Policy.load(ROOT / "policy.json")
    hostel = Receipt("razorpay", "pay_H", 45000, datetime(2026, 12, 2, tzinfo=IST), "captured", order_id="order_H")
    part = Receipt("bank", "UTR_P", 45000, datetime(2026, 12, 5, tzinfo=IST), "credited", remark="FEES 23AD001")
    idents = {"pay_H": Identification(sid, 1.0, "order_id", "order", "D-H"),
              "UTR_P": Identification(sid, 0.98, "roll_no", "roll")}
    ds.ledger_refs.add("pay_H")
    out = {d.ref: d for d in Resolver(ds, pol).resolve([hostel, part], idents)}
    assert out["pay_H"].action == M.NO_ACTION
    assert out["UTR_P"].demand_id == "D-23AD001" and out["UTR_P"].action == M.RECORD_PARTIAL


def test_bank_statement_import_parses_credits_and_skips_debits():
    from feeloop.api import _parse_statement
    csv_text = "Txn Date,Description,Ref No,Debit,Credit\n18/12/2026,NEFT-SBIN0001234-RAJA PONNUSAMY-FEES 23AD010,R1,,90000.00\n18/12/2026,BANK CHARGES,R2,590.00,\n"
    rows, skipped = _parse_statement(csv_text)
    assert len(rows) == 1 and rows[0]["amount"] == 90000.0 and rows[0]["utr"] == "R1"
    assert skipped[0]["why"] == "not a credit"


def test_policy_rejects_unsafe_values():
    from fastapi.testclient import TestClient
    from feeloop.api import app
    c = TestClient(app)
    assert c.put("/api/policy", json={"min_identification_confidence": 0.2}).status_code == 400
    assert c.get("/api/policy").json()["min_identification_confidence"] >= 0.5
