"""Work out which student an incoming payment belongs to.

Order of evidence, strongest first:
  1. Razorpay order id  -> demand -> student
  2. Counter receipt    -> student id typed at the counter
  3. Roll number found in notes / narration
  4. Parent phone or email on the Razorpay payment
  5. Fuzzy name match (payer name, student name in notes, first name in remark) + amount
  6. Optional LLM tie-break, only between the top fuzzy candidates
Anything below the confidence bar is returned unidentified with candidates for a human.
"""
from __future__ import annotations

import re

from rapidfuzz import fuzz

from .loaders import Dataset
from .models import Identification, Receipt

ROLL_RE = re.compile(r"\b(2\d)\s?(CS|IT|AD|EC|ME|CE)\s?(\d{3})\b", re.I)
GENERIC_WORDS = {"FEES", "FEE", "COLLEGE", "PAYMENT", "TUITION", "TRF", "TRANSFER", "HOSTEL", "VIA", "QR", "LINK"}


def _norm(s: str) -> str:
    return re.sub(r"[^A-Z ]", " ", (s or "").upper()).strip()


def _digits10(s: str) -> str:
    d = re.sub(r"\D", "", s or "")
    return d[-10:]


def is_initials_only(name: str) -> bool:
    """'M DURAI', 'R KUMAR': a single-letter token plus at most one more word is not enough to be sure."""
    toks = _norm(name).split()
    return 0 < len(toks) <= 2 and any(len(t) == 1 for t in toks)


def name_similarity(a: str, b: str) -> float:
    a, b = _norm(a), _norm(b)
    if not a or not b:
        return 0.0
    s1 = fuzz.token_sort_ratio(a, b) / 100
    s2 = fuzz.ratio(a.replace(" ", ""), b.replace(" ", "")) / 100
    sim = max(s1, s2)
    if is_initials_only(a) or is_initials_only(b) or _squashed_initials(a, b) or _squashed_initials(b, a):
        sim = min(sim, 0.75)   # policy: initials alone never clear the confidence bar
    return sim


def _squashed_initials(a: str, b: str) -> bool:
    """UPI narrations drop spaces: 'R MARIMUTHU' arrives as 'RMARIMUTHU'. Still initials only."""
    if " " in a:
        return False
    toks = b.split()
    if len(toks) < 2:
        return False
    first, last = toks[0], toks[-1]
    return a in (first[0] + last, last + first[0])


class Identifier:
    def __init__(self, ds: Dataset, policy, llm=None):
        self.ds, self.policy, self.llm = ds, policy, llm
        self.by_phone, self.by_email = {}, {}
        for sid, s in ds.students.items():
            self.by_phone.setdefault(_digits10(s["parent_phone"]), []).append(sid)
            self.by_email.setdefault(s["parent_email"].lower(), []).append(sid)

    # ---- strong signals -------------------------------------------------
    def _strong(self, r: Receipt) -> Identification | None:
        if r.order_id and r.order_id in self.ds.orders:
            notes = self.ds.orders[r.order_id].get("notes", {})
            did = notes.get("demand_id")
            sid = notes.get("student_id") or (self.ds.demands.get(did) or {}).get("student_id")
            if sid in self.ds.students:
                return Identification(sid, 1.0, "order_id", f"Razorpay order {r.order_id} was created for {did}", did)
        if r.student_hint in self.ds.students:
            return Identification(r.student_hint, 1.0, "counter_receipt", "Student id entered at fee counter", r.demand_hint)
        text = " ".join([str(r.notes.get("roll_no", "")), r.remark, r.payer_name])
        for m in ROLL_RE.finditer(text):
            sid = f"{m.group(1)}{m.group(2).upper()}{m.group(3)}"
            if sid in self.ds.students:
                # Cross-check: a typed roll number can be one digit off and point at another real student.
                # If the payer's name is present and does not fit this student, do not trust the roll number.
                name_fit = self._name_fit(r.payer_name, sid) if r.payer_name else 1.0
                rival = None
                if r.payer_name and name_fit < 0.85:
                    rival = max(((self._name_fit(r.payer_name, o), o) for o in self.ds.students if o != sid),
                                default=(0.0, None))
                # trust the roll number unless the payer's name clearly belongs to a different student
                if name_fit >= 0.85 or not rival or rival[0] < 0.85 or rival[0] - name_fit < 0.15:
                    return Identification(sid, 0.98, "roll_no", f"Roll number {sid} found in payment text"
                                          + (f"; payer name agrees ({name_fit:.2f})" if r.payer_name else ""))
                self._roll_conflict = (sid, name_fit)
        # A phone or email shared by siblings identifies the family, not the child: only unique hits count.
        hits = self.by_phone.get(_digits10(r.contact), []) if r.contact else []
        if len(hits) == 1:
            return Identification(hits[0], 0.95, "parent_phone", "Payer phone matches parent phone on record")
        hits = self.by_email.get(r.email.lower(), []) if r.email else []
        if len(hits) == 1:
            return Identification(hits[0], 0.93, "parent_email", "Payer email matches parent email on record")
        return None

    def _name_fit(self, name: str, sid: str) -> float:
        s = self.ds.students[sid]
        return max(name_similarity(name, s["parent_name"]), name_similarity(name, s["name"]))

    # ---- fuzzy ------------------------------------------------------------
    def _open_amounts(self, sid: str) -> list[float]:
        return [d["amount"] for d in self.ds.demands_by_student.get(sid, [])]

    def _score(self, r: Receipt, s: dict) -> tuple[float, str]:
        names = [x for x in [r.payer_name, str(r.notes.get("student_name", ""))] if x]
        best, why = 0.0, ""
        for n in names:
            for label, target in (("parent", s["parent_name"]), ("student", s["name"])):
                sim = name_similarity(n, target)
                if sim > best:
                    best, why = sim, f"'{n}' ~ {label} '{target}' ({sim:.2f})"
        remark_tokens = set(_norm(r.remark).split()) - GENERIC_WORDS
        if s["name"].split()[0].upper() in remark_tokens:
            best = min(1.0, best + 0.05)
            why += f"; remark mentions '{s['name'].split()[0]}'"
        tol = self.policy.amount_tolerance_inr
        amts = self._open_amounts(s["student_id"])
        if any(abs(a - r.amount) <= tol for a in amts):
            amt_score, amt_why = 1.0, "amount equals a due"
        elif any(abs(a - r.amount) <= 0.3 * a for a in amts):
            amt_score, amt_why = 0.5, "amount close to a due"
        else:
            amt_score, amt_why = 0.0, "amount does not fit any due"
        return 0.85 * best + 0.15 * amt_score, f"{why}; {amt_why}" if why else amt_why

    def identify(self, r: Receipt) -> Identification:
        self._roll_conflict = None
        strong = self._strong(r)
        if strong:
            return strong
        conflict = self._roll_conflict
        scored = sorted(((self._score(r, s), sid) for sid, s in self.ds.students.items()),
                        key=lambda x: x[0][0], reverse=True)
        top = [{"student_id": sid, "score": round(sc, 3), "why": why} for (sc, why), sid in scored[:5]]
        if not top:
            return Identification(None, 0.0, "none", "No students on record")
        best, second = top[0]["score"], (top[1]["score"] if len(top) > 1 else 0.0)
        if best >= self.policy.min_identification_confidence and best - second >= self.policy.min_identification_margin:
            why = top[0]["why"]
            if conflict:
                why += (f"; ignored roll number {conflict[0]} in the remark because its name does not match "
                        f"the payer ({conflict[1]:.2f})")
            return Identification(top[0]["student_id"], best, "fuzzy_name", why, candidates=top[:3])
        if self.llm is not None and best >= 0.6:
            pick = self.llm.tie_break(r, [dict(c, **self._public(c["student_id"])) for c in top])
            if pick and pick.get("student_id") in {c["student_id"] for c in top} and pick.get("confidence", 0) >= 0.8:
                return Identification(pick["student_id"], float(pick["confidence"]), "llm_tiebreak",
                                      pick.get("reason", "LLM picked between close candidates"), candidates=top[:3])
        why = f"Best match {best:.2f}, runner-up {second:.2f}: not confident enough"
        if conflict:
            why += f"; roll number {conflict[0]} in the remark does not match the payer name"
        sib = self._sibling_split(r, top)
        if sib:
            names = " + ".join(f"{x['student_id']} (₹{x['amount']:,.0f})" for x in sib)
            return Identification(None, best, "sibling_split",
                                  f"Payer matches the parent of {len(sib)} siblings and the amount equals their "
                                  f"combined current dues: {names}", candidates=top[:3], splits=sib)
        return Identification(None, best, "unidentified", why, candidates=top[:3])

    def _current_due(self, sid: str) -> float:
        dem = sorted(self.ds.demands_by_student.get(sid, []), key=lambda d: d["due_date"])
        return dem[0]["amount"] if dem else 0.0

    def _sibling_split(self, r: Receipt, top: list) -> list | None:
        """One transfer covering two children with the same parent is common. Propose the split."""
        if not top or top[0]["score"] < 0.8:
            return None
        tied = [c["student_id"] for c in top if abs(c["score"] - top[0]["score"]) < 0.01]
        parents = {self.ds.students[sid]["parent_name"] for sid in tied}
        if len(tied) >= 2 and len(parents) == 1:
            total = sum(self._current_due(sid) for sid in tied)
            if abs(total - r.amount) <= self.policy.amount_tolerance_inr:
                return [{"student_id": sid, "amount": self._current_due(sid)} for sid in sorted(tied)]
        return None

    def _public(self, sid: str) -> dict:
        s = self.ds.students[sid]
        return {"student_name": s["name"], "parent_name": s["parent_name"], "dept": s["dept"],
                "year": s["year"], "dues": self._open_amounts(sid)}
