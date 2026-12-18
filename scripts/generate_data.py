"""Generate a synthetic college fee dataset with ground truth labels.

Sources produced (all in data/):
  students.json         student master (roll no, names, parent phone/email)
  demands.json          fee demands (what each student owes)
  orders.json           Razorpay orders created by the fee portal
  razorpay_payments.json  Razorpay-shaped payment objects (captured, failed, authorized)
  bank_credits.json     NEFT / IMPS / UPI credits straight into the college bank account
  counter_receipts.json cash / DD collected at the fee counter
  ledger.json           what the college ERP has recorded so far
  ground_truth.json     the correct student and the correct action for every receipt

Nothing here is real data. Run:  python scripts/generate_data.py --students 240 --seed 42
"""
from __future__ import annotations

import argparse
import json
import random
import string
from datetime import datetime, timedelta, timezone
from pathlib import Path

IST = timezone(timedelta(hours=5, minutes=30))
AS_OF = datetime(2026, 12, 18, 18, 0, tzinfo=IST)

FIRST_NAMES = [
    "Karthik", "Priya", "Arun", "Divya", "Vignesh", "Keerthana", "Surya", "Nivetha",
    "Harish", "Sneha", "Pradeep", "Kavya", "Ashwin", "Meena", "Rahul", "Swetha",
    "Gokul", "Janani", "Sanjay", "Pooja", "Vishnu", "Aishwarya", "Dinesh", "Ramya",
    "Naveen", "Lakshmi", "Bharath", "Deepika", "Manoj", "Harini", "Sathish", "Anitha",
    "Yogesh", "Brindha", "Ajith", "Sowmya", "Mohan", "Revathi", "Sharan", "Thaslima",
]
FATHER_NAMES = [
    "Ramesh", "Suresh", "Murugan", "Senthil", "Kumar", "Rajendran", "Balaji", "Ganesan",
    "Krishnan", "Selvam", "Shankar", "Venkatesh", "Palani", "Mani", "Ravi", "Saravanan",
    "Elango", "Mohan", "Prakash", "Anbu", "Arumugam", "Natarajan", "Sekar", "Raja",
    "Velu", "Kannan", "Subramani", "Jayakumar", "Ilango", "Chandran",
]
GRANDFATHER_NAMES = [
    "Kumar", "Raman", "Pillai", "Swamy", "Natesan", "Gopal", "Durai", "Pandian",
    "Sundaram", "Iyer", "Velan", "Rajan", "Ponnusamy", "Marimuthu", "Arjunan",
]
UNKNOWN_PAYERS = ["VASANTH TRADERS", "M ABDUL RAHIM", "SRI BALAJI AGENCIES", "K JOSEPH",
                  "NIRMALA DEVI", "PRABHU S", "GLOBAL EXPORTS", "R THENMOZHI"]
DEPTS = {"CS": 85000, "IT": 80000, "AD": 90000, "EC": 75000, "ME": 65000, "CE": 60000}
BATCH_FOR_YEAR = {1: "26", 2: "25", 3: "24", 4: "23"}
IFSC = ["SBIN0001234", "HDFC0000456", "ICIC0002211", "IOBA0000789", "CNRB0003344", "IDIB000T012"]
HOSTEL_FEE = 45000
CURRENT_TERM = "EVEN-2026-27"
NEXT_TERM = "ODD-2027-28"

# scenario -> weight (applied to each student's current tuition demand)
SCENARIOS = {
    "clean_online": 30, "clean_counter": 9, "missed_webhook": 11, "bank_roll": 6,
    "bank_name": 5, "qr_phone": 4, "qr_name": 4, "dup_counter_online": 5,
    "dup_online_twice": 4, "overpay_link": 2, "overpay_bank": 2, "underpay": 3,
    "late_auth_unpaid": 2, "late_auth_paid": 2, "failed_then_success": 4,
    "unidentifiable": 2, "ambiguous_name": 2, "not_paid": 6,
}
# Harder, messier cases used only for the held-out set (--hard). The agent was not tuned on these.
HARD_SCENARIOS = {
    "roll_typo": 5,          # roll number mistyped in the NEFT remark (may point at another real student)
    "two_typos": 4,          # parent name with two typos, no roll number
    "initials_name": 3,      # "R KUMAR": initials only, not enough to be sure
    "bank_charges": 3,       # NEFT arrives a little short because the sender's bank deducted charges
    "sibling_combined": 4,   # one parent pays two siblings' fees in a single transfer
}


def rid(prefix: str, rng: random.Random, n: int = 14) -> str:
    return prefix + "".join(rng.choices(string.ascii_letters + string.digits, k=n))


def ts(dt: datetime) -> int:
    return int(dt.timestamp())


def typo(s: str, rng: random.Random) -> str:
    """Drop or swap one letter, the way names get mangled in bank narrations."""
    if len(s) < 5:
        return s
    i = rng.randrange(1, len(s) - 2)
    if rng.random() < 0.5:
        return s[:i] + s[i + 1:]
    return s[:i] + s[i + 1] + s[i] + s[i + 2:]


def build(n_students: int, seed: int, hard: bool = False) -> dict:
    rng = random.Random(seed)
    combos = [(f, fa, g) for f in FIRST_NAMES for fa in FATHER_NAMES for g in GRANDFATHER_NAMES]
    rng.shuffle(combos)
    used_student_names, used_parent_names = set(), set()
    students, demands, orders = [], [], []
    payments, bank, counter, ledger, truth = [], [], [], [], []
    seq = {d: {y: 1 for y in BATCH_FOR_YEAR} for d in DEPTS}

    for first, father, grand in combos:
        if len(students) >= n_students:
            break
        sname, pname = f"{first} {father}", f"{father} {grand}"
        if sname in used_student_names or pname in used_parent_names:
            continue
        used_student_names.add(sname)
        used_parent_names.add(pname)
        dept = rng.choice(list(DEPTS))
        year = rng.choice([1, 2, 3, 4])
        roll = f"{BATCH_FOR_YEAR[year]}{dept}{seq[dept][year]:03d}"
        seq[dept][year] += 1
        phone = "+919" + "".join(rng.choices(string.digits, k=9))
        email = f"{father.lower()}.{grand.lower()}{rng.randint(1, 99)}@gmail.com"
        students.append({
            "student_id": roll, "name": sname, "parent_name": pname, "dept": dept,
            "year": year, "parent_phone": phone, "parent_email": email,
            "hosteller": rng.random() < 0.25,
        })

    def add_demand(stu, head, term, amount, due):
        d = {"demand_id": f"D-{stu['student_id']}-{head[:3]}-{term}", "student_id": stu["student_id"],
             "fee_head": head, "term": term, "amount": amount, "due_date": due}
        demands.append(d)
        return d

    def new_order(d):
        o = {"id": rid("order_", rng), "entity": "order", "amount": d["amount"] * 100,
             "currency": "INR", "receipt": d["demand_id"],
             "notes": {"demand_id": d["demand_id"], "student_id": d["student_id"]}}
        orders.append(o)
        return o

    def when(day_lo=1, day_hi=17):
        return datetime(2026, 12, rng.randint(day_lo, day_hi), rng.randint(8, 21),
                        rng.randint(0, 59), tzinfo=IST)

    def rzp(d, stu, amount, status="captured", order=True, at=None, notes=None, contact=None):
        at = at or when()
        o = new_order(d) if order else None
        p = {"id": rid("pay_", rng), "entity": "payment", "amount": amount * 100, "currency": "INR",
             "status": status, "order_id": o["id"] if o else None,
             "method": rng.choice(["upi", "upi", "upi", "card", "netbanking"]),
             "captured": status == "captured", "amount_refunded": 0, "refund_status": None,
             "description": "College fee" if order else "Fee payment via QR / payment link",
             "email": stu["parent_email"] if order else rng.choice([stu["parent_email"], "void@razorpay.com"]),
             "contact": contact or (stu["parent_phone"] if order else "+91" + "".join(rng.choices(string.digits, k=10))),
             "vpa": None, "notes": notes or {}, "created_at": ts(at)}
        if p["method"] == "upi":
            p["vpa"] = f"{stu['parent_name'].split()[0].lower()}{rng.randint(10, 9999)}@ok{rng.choice(['axis', 'hdfcbank', 'sbi', 'icici'])}"
        payments.append(p)
        return p

    def bank_credit(amount, payer, remark, at=None):
        at = at or when()
        rail = rng.choice(["NEFT", "IMPS", "UPI"])
        ref = rail[0] + "".join(rng.choices(string.digits, k=11))
        if rail == "NEFT":
            narr = f"NEFT-{rng.choice(IFSC)}-{payer.upper()}-{remark}"
        elif rail == "IMPS":
            narr = f"IMPS/{ref[1:]}/{payer.upper()}/{remark}"
        else:
            narr = f"UPI/{ref[1:]}/{payer.upper().replace(' ', '')}/{remark}"
        b = {"utr": ref, "date": at.isoformat(), "amount": amount, "narration": narr, "rail": rail}
        bank.append(b)
        return b

    def counter_rcpt(stu, d, amount, at=None):
        at = at or when()
        c = {"receipt_no": f"CR-{len(counter) + 1:05d}", "student_id": stu["student_id"],
             "demand_id": d["demand_id"], "amount": amount, "mode": rng.choice(["cash", "dd"]),
             "date": at.isoformat()}
        counter.append(c)
        return c

    def record(source, ref, stu, d, amount, at):
        ledger.append({"entry_id": f"L-{len(ledger) + 1:05d}", "source": source, "ref": ref,
                       "student_id": stu["student_id"], "demand_id": d["demand_id"],
                       "amount": amount, "recorded_at": at})

    def label(source, ref, stu, d, action, scenario):
        truth.append({"source": source, "ref": ref,
                      "true_student_id": stu["student_id"] if stu else None,
                      "true_demand_id": d["demand_id"] if d else None,
                      "expected_action": action, "scenario": scenario})

    table = dict(SCENARIOS, **HARD_SCENARIOS) if hard else SCENARIOS
    names = list(table)
    weights = [table[k] for k in names]
    common_first = {}
    for s in students:
        common_first.setdefault(s["parent_name"].split()[0], []).append(s)

    for stu in list(students):
        if stu.get("_sibling"):
            continue
        amt = DEPTS[stu["dept"]]
        cur = add_demand(stu, "TUITION", CURRENT_TERM, amt, "2026-12-20")
        has_future = stu["year"] < 4
        if has_future:
            add_demand(stu, "TUITION", NEXT_TERM, amt, "2027-06-30")
        dup_action = "ADJUST" if has_future else "REFUND"
        sc = rng.choices(names, weights)[0]
        if sc == "ambiguous_name" and len(common_first[stu["parent_name"].split()[0]]) < 2:
            sc = "bank_roll"

        if sc == "clean_online":
            p = rzp(cur, stu, amt)
            record("razorpay", p["id"], stu, cur, amt, p["created_at"])
            label("razorpay", p["id"], stu, cur, "NO_ACTION", sc)
        elif sc == "clean_counter":
            c = counter_rcpt(stu, cur, amt)
            record("counter", c["receipt_no"], stu, cur, amt, c["date"])
            label("counter", c["receipt_no"], stu, cur, "NO_ACTION", sc)
        elif sc == "missed_webhook":
            p = rzp(cur, stu, amt)
            label("razorpay", p["id"], stu, cur, "RECORD", sc)
        elif sc == "bank_roll":
            remark = rng.choice([stu["student_id"], f"FEES {stu['student_id']}", f"{stu['student_id']} TUITION"])
            b = bank_credit(amt, stu["parent_name"], remark)
            label("bank", b["utr"], stu, cur, "RECORD", sc)
        elif sc == "bank_name":
            payer = typo(stu["parent_name"], rng) if rng.random() < 0.5 else stu["parent_name"]
            remark = rng.choice(["FEES", "COLLEGE FEE", f"FEE {stu['name'].split()[0].upper()}"])
            b = bank_credit(amt, payer, remark)
            label("bank", b["utr"], stu, cur, "RECORD", sc)
        elif sc == "qr_phone":
            p = rzp(cur, stu, amt, order=False, contact=stu["parent_phone"])
            label("razorpay", p["id"], stu, cur, "RECORD", sc)
        elif sc == "qr_name":
            p = rzp(cur, stu, amt, order=False, notes={"student_name": rng.choice([stu["name"], stu["name"].upper(), typo(stu["name"], rng)])})
            label("razorpay", p["id"], stu, cur, "RECORD", sc)
        elif sc == "dup_counter_online":
            t1 = when(1, 9)
            c = counter_rcpt(stu, cur, amt, at=t1)
            record("counter", c["receipt_no"], stu, cur, amt, c["date"])
            label("counter", c["receipt_no"], stu, cur, "NO_ACTION", sc)
            p = rzp(cur, stu, amt, at=when(10, 17))
            if rng.random() < 0.5:
                record("razorpay", p["id"], stu, cur, amt, p["created_at"])
            label("razorpay", p["id"], stu, cur, dup_action, sc)
        elif sc == "dup_online_twice":
            p1 = rzp(cur, stu, amt, at=when(1, 9))
            record("razorpay", p1["id"], stu, cur, amt, p1["created_at"])
            label("razorpay", p1["id"], stu, cur, "NO_ACTION", sc)
            p2 = rzp(cur, stu, amt, at=when(10, 17))
            if rng.random() < 0.5:
                record("razorpay", p2["id"], stu, cur, amt, p2["created_at"])
            label("razorpay", p2["id"], stu, cur, dup_action, sc)
        elif sc == "overpay_link":
            extra = rng.choice([500, 1500, 5000, 10000])
            p = rzp(cur, stu, amt + extra, order=False, notes={"roll_no": stu["student_id"]})
            label("razorpay", p["id"], stu, cur,
                  "RECORD_AND_ADJUST_EXCESS" if has_future else "RECORD_AND_REFUND_EXCESS", sc)
        elif sc == "overpay_bank":
            extra = rng.choice([1000, 2500, 5000])
            b = bank_credit(amt + extra, stu["parent_name"], f"FEES {stu['student_id']}")
            label("bank", b["utr"], stu, cur,
                  "RECORD_AND_ADJUST_EXCESS" if has_future else "RECORD_AND_ESCALATE_EXCESS", sc)
        elif sc == "underpay":
            short = rng.choice([5000, 10000, 20000])
            if rng.random() < 0.5:
                b = bank_credit(amt - short, stu["parent_name"], stu["student_id"])
                label("bank", b["utr"], stu, cur, "RECORD_PARTIAL", sc)
            else:
                p = rzp(cur, stu, amt - short, order=False, notes={"roll_no": stu["student_id"]})
                label("razorpay", p["id"], stu, cur, "RECORD_PARTIAL", sc)
        elif sc == "late_auth_unpaid":
            p = rzp(cur, stu, amt, status="authorized")
            label("razorpay", p["id"], stu, cur, "CAPTURE_AND_RECORD", sc)
        elif sc == "late_auth_paid":
            p1 = rzp(cur, stu, amt, at=when(1, 12))
            record("razorpay", p1["id"], stu, cur, amt, p1["created_at"])
            label("razorpay", p1["id"], stu, cur, "NO_ACTION", sc)
            p2 = rzp(cur, stu, amt, status="authorized", at=when(13, 17))
            label("razorpay", p2["id"], stu, cur, "LET_AUTO_REFUND", sc)
        elif sc == "failed_then_success":
            t = when(2, 15)
            p1 = rzp(cur, stu, amt, status="failed", at=t)
            label("razorpay", p1["id"], stu, cur, "NO_ACTION", sc)
            p2 = rzp(cur, stu, amt, at=t + timedelta(minutes=rng.randint(3, 40)))
            if rng.random() < 0.6:
                record("razorpay", p2["id"], stu, cur, amt, p2["created_at"])
                label("razorpay", p2["id"], stu, cur, "NO_ACTION", sc)
            else:
                label("razorpay", p2["id"], stu, cur, "RECORD", sc)
        elif sc == "unidentifiable":
            b = bank_credit(amt, rng.choice(UNKNOWN_PAYERS), rng.choice(["FEES", "PAYMENT", "TRF"]))
            label("bank", b["utr"], None, None, "ESCALATE", sc)
        elif sc == "ambiguous_name":
            b = bank_credit(amt, stu["parent_name"].split()[0], "FEES")
            label("bank", b["utr"], stu, cur, "ESCALATE", sc)
        elif sc == "roll_typo":
            num = stu["student_id"][-3:]
            bad = stu["student_id"][:-3] + (num[0] + num[2] + num[1] if num[1] != num[2] else num.lstrip("0"))
            b = bank_credit(amt, stu["parent_name"], f"FEES {bad}")
            label("bank", b["utr"], stu, cur, "RECORD", sc)
        elif sc == "two_typos":
            b = bank_credit(amt, typo(typo(stu["parent_name"], rng), rng), rng.choice(["FEES", "COLLEGE FEE"]))
            label("bank", b["utr"], stu, cur, "RECORD", sc)
        elif sc == "initials_name":
            f, g = stu["parent_name"].split()
            b = bank_credit(amt, f"{f[0]} {g}", "FEES")
            label("bank", b["utr"], stu, cur, "ESCALATE", sc)
        elif sc == "bank_charges":
            b = bank_credit(amt - rng.choice([15, 25, 50]), stu["parent_name"], f"FEES {stu['student_id']}")
            label("bank", b["utr"], stu, cur, "RECORD_PARTIAL", sc)
        elif sc == "sibling_combined":
            first = rng.choice([x for x in FIRST_NAMES if x != stu["name"].split()[0]])
            dept2, year2 = rng.choice(list(DEPTS)), rng.choice([1, 2, 3, 4])
            roll2 = f"{BATCH_FOR_YEAR[year2]}{dept2}{seq[dept2][year2]:03d}"
            seq[dept2][year2] += 1
            sib = dict(stu, student_id=roll2, name=f"{first} {stu['name'].split()[1]}", dept=dept2,
                       year=year2, hosteller=False, _sibling=True)
            students.append(sib)
            d2 = add_demand(sib, "TUITION", CURRENT_TERM, DEPTS[dept2], "2026-12-20")
            if year2 < 4:
                add_demand(sib, "TUITION", NEXT_TERM, DEPTS[dept2], "2027-06-30")
            b = bank_credit(amt + d2["amount"], stu["parent_name"], "FEES")
            label("bank", b["utr"], stu, cur, "SPLIT_SIBLINGS", sc)
            truth[-1]["expected_splits"] = sorted([stu["student_id"], sib["student_id"]])
        # not_paid: no receipt

        if stu["hosteller"]:
            h = add_demand(stu, "HOSTEL", CURRENT_TERM, HOSTEL_FEE, "2026-12-20")
            r = rng.random()
            if r < 0.7:
                p = rzp(h, stu, HOSTEL_FEE)
                record("razorpay", p["id"], stu, h, HOSTEL_FEE, p["created_at"])
                label("razorpay", p["id"], stu, h, "NO_ACTION", "hostel_clean")
            elif r < 0.9:
                p = rzp(h, stu, HOSTEL_FEE)
                label("razorpay", p["id"], stu, h, "RECORD", "hostel_missed_webhook")

    return {"students": students, "demands": demands, "orders": orders,
            "razorpay_payments": payments, "bank_credits": bank, "counter_receipts": counter,
            "ledger": ledger, "ground_truth": truth,
            "meta": {"as_of": AS_OF.isoformat(), "seed": seed, "hard": hard, "n_students": len(students)}}


def write_sample_statement(data: dict, out: Path, rows: int = 6):
    """A bank statement CSV to try the Import page with: credits for students who have not paid yet."""
    import csv
    paid = {g["true_student_id"] for g in data["ground_truth"]}
    unpaid = [s for s in data["students"] if s["student_id"] not in paid and not s.get("_sibling")]
    rng = random.Random(1)
    rng.shuffle(unpaid)
    due = {d["student_id"]: d["amount"] for d in data["demands"] if d["term"] == CURRENT_TERM and d["fee_head"] == "TUITION"}
    lines = []
    for i, s in enumerate(unpaid[: rows - 2]):
        payer = s["parent_name"].upper()
        narr = f"NEFT-SBIN0001234-{payer}-FEES {s['student_id']}" if i % 2 == 0 else f"UPI/6{i}1234567/{payer.replace(' ', '')}/COLLEGE FEE"
        lines.append(["18/12/2026", narr, f"IMP{i:05d}", "", f"{due[s['student_id']]:.2f}"])
    lines.append(["18/12/2026", "NEFT-HDFC0000456-ANBU TRADERS-PAYMENT", "IMP00090", "", "42000.00"])
    lines.append(["18/12/2026", "BANK CHARGES DEC-26", "IMP00091", "590.00", ""])
    with open(out / "sample_bank_statement.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["Txn Date", "Description", "Ref No", "Debit", "Credit"])
        w.writerows(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--students", type=int, default=260)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--hard", action="store_true", default=True, help="include messy real-world scenarios (default)")
    ap.add_argument("--easy", dest="hard", action="store_false", help="clean scenarios only")
    ap.add_argument("--out", default=str(Path(__file__).resolve().parent.parent / "data"))
    a = ap.parse_args()
    data = build(a.students, a.seed, a.hard)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    for k, v in data.items():
        (out / f"{k}.json").write_text(json.dumps(v, indent=1))
    write_sample_statement(data, out)
    gt = data["ground_truth"]
    by = {}
    for g in gt:
        by[g["expected_action"]] = by.get(g["expected_action"], 0) + 1
    print(f"students={len(data['students'])} demands={len(data['demands'])} receipts={len(gt)} "
          f"(razorpay={len(data['razorpay_payments'])}, bank={len(data['bank_credits'])}, "
          f"counter={len(data['counter_receipts'])}) ledger_entries={len(data['ledger'])}")
    for k in sorted(by):
        print(f"  {k:28s} {by[k]}")


if __name__ == "__main__":
    main()
