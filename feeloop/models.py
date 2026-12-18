"""Core data shapes. Amounts are in rupees (float) inside FeeLoop; the gateway layer converts to paise."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Optional

# Decisions the agent can take for one incoming payment (a "receipt").
NO_ACTION = "NO_ACTION"
RECORD = "RECORD"                          # post a confirmed payment to the student ledger
RECORD_PARTIAL = "RECORD_PARTIAL"          # post it, and remind the parent about the balance
CAPTURE_AND_RECORD = "CAPTURE_AND_RECORD"  # late-authorised payment for an unpaid due
LET_AUTO_REFUND = "LET_AUTO_REFUND"        # late-authorised payment for an already paid due: do not capture
ADJUST = "ADJUST"                          # duplicate payment: carry it to the student's next due
REFUND = "REFUND"                          # duplicate payment: refund through Razorpay
RECORD_AND_ADJUST_EXCESS = "RECORD_AND_ADJUST_EXCESS"
RECORD_AND_REFUND_EXCESS = "RECORD_AND_REFUND_EXCESS"
RECORD_AND_ESCALATE_EXCESS = "RECORD_AND_ESCALATE_EXCESS"
SPLIT_SIBLINGS = "SPLIT_SIBLINGS"          # one transfer covers siblings' fees: propose a split, parent confirms
ESCALATE = "ESCALATE"                      # a human must decide

MONEY_OUT = {REFUND, RECORD_AND_REFUND_EXCESS}
ALL_ACTIONS = [NO_ACTION, RECORD, RECORD_PARTIAL, CAPTURE_AND_RECORD, LET_AUTO_REFUND, ADJUST,
               REFUND, RECORD_AND_ADJUST_EXCESS, RECORD_AND_REFUND_EXCESS,
               RECORD_AND_ESCALATE_EXCESS, SPLIT_SIBLINGS, ESCALATE]

# How the payer was identified, strongest first.
STRONG_METHODS = {"order_id", "counter_receipt", "roll_no", "parent_phone", "parent_email"}


@dataclass
class Receipt:
    source: str              # razorpay | bank | counter
    ref: str                 # payment id, UTR, or counter receipt no
    amount: float
    at: datetime
    status: str              # captured | authorized | failed | credited
    order_id: Optional[str] = None
    payer_name: str = ""
    remark: str = ""
    contact: str = ""
    email: str = ""
    vpa: str = ""
    notes: dict = field(default_factory=dict)
    student_hint: Optional[str] = None
    demand_hint: Optional[str] = None
    raw: dict = field(default_factory=dict)


@dataclass
class Identification:
    student_id: Optional[str]
    confidence: float
    method: str
    evidence: str
    demand_id: Optional[str] = None
    candidates: list = field(default_factory=list)
    splits: list = field(default_factory=list)   # [{"student_id", "amount"}] for sibling transfers


@dataclass
class Decision:
    ref: str
    source: str
    action: str
    student_id: Optional[str]
    demand_id: Optional[str]
    amount: float
    applied: float = 0.0          # amount applied to the demand
    excess: float = 0.0           # amount carried forward or refunded
    carry_to: Optional[str] = None  # demand that receives a carried-forward credit
    reason: str = ""
    flags: list = field(default_factory=list)
    identification: Optional[Identification] = None
    splits: list = field(default_factory=list)   # [{"student_id", "demand_id", "amount"}]

    def to_dict(self) -> dict:
        d = asdict(self)
        return d
