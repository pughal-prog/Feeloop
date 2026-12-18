# FeeLoop evaluation report

Receipts scored: **326**  
Decision accuracy: **99.7%**  
Identification accuracy (where the student is knowable): **99.7%**  
Soft (fuzzy or LLM) matches: 29/29 correct  
Throughput: **9,376 receipts/min** (end to end, incl. audit writes)

## Money safety

- Wrongly refunded: ₹0
- Posted to the wrong student: ₹0
- Duplicates missed: ₹0

## Money found

- Recorded that the ERP had missed: ₹8,554,830
- Cleared from suspense (bank/QR money with no order id): ₹5,619,830
- Duplicate or excess money found: ₹1,396,500
- Parents debited with no receipt beyond the SLA: 46

## Per action

| Action | Support | Precision | Recall |
|---|---|---|---|
| NO_ACTION | 165 | 1.0 | 1.0 |
| RECORD | 97 | 1.0 | 0.99 |
| RECORD_PARTIAL | 12 | 1.0 | 1.0 |
| CAPTURE_AND_RECORD | 2 | 1.0 | 1.0 |
| LET_AUTO_REFUND | 3 | 1.0 | 1.0 |
| ADJUST | 11 | 1.0 | 1.0 |
| REFUND | 4 | 1.0 | 1.0 |
| RECORD_AND_ADJUST_EXCESS | 10 | 1.0 | 1.0 |
| SPLIT_SIBLINGS | 6 | 1.0 | 1.0 |
| ESCALATE | 16 | 0.941 | 1.0 |

## By scenario

| Scenario | Correct / Total |
|---|---|
| ambiguous_name | 6/6 |
| bank_charges | 7/7 |
| bank_name | 12/12 |
| bank_roll | 14/14 |
| clean_counter | 19/19 |
| clean_online | 73/73 |
| dup_counter_online | 20/20 |
| dup_online_twice | 10/10 |
| failed_then_success | 20/20 |
| hostel_clean | 37/37 |
| hostel_missed_webhook | 15/15 |
| initials_name | 4/4 |
| late_auth_paid | 6/6 |
| late_auth_unpaid | 2/2 |
| missed_webhook | 27/27 |
| overpay_bank | 6/6 |
| overpay_link | 4/4 |
| qr_name | 7/7 |
| qr_phone | 5/5 |
| roll_typo | 10/10 |
| sibling_combined | 6/6 |
| two_typos | 4/5 |
| underpay | 5/5 |
| unidentifiable | 6/6 |

## Errors (1)

- `U78357419432` two_typos: expected RECORD, got ESCALATE (true 26ME011, got None, via unidentified: Best match 0.81, runner-up 0.72: not confident enough)

## Unresolved exceptions left for humans (28)

| Ref | ₹ | Action | Status | Why |
|---|---|---|---|---|
| `pay_rCpKMPJWnnufaW` | 60,000 | REFUND | PENDING_APPROVAL | Refund of ₹60,000 waiting for approval: ₹60,000 is above the auto-refund limit of ₹50,000. |
| `pay_e6uaYTM47SNkgD` | 60,000 | REFUND | PENDING_APPROVAL | Refund of ₹60,000 waiting for approval: ₹60,000 is above the auto-refund limit of ₹50,000. |
| `pay_6pUND4YrJNwMZw` | 80,000 | REFUND | PENDING_APPROVAL | Refund of ₹80,000 waiting for approval: ₹80,000 is above the auto-refund limit of ₹50,000. |
| `pay_7OD4HeurTZBWhs` | 65,000 | CAPTURE_AND_RECORD | FAILED | Gateway error: BAD_REQUEST_ERROR: capture not allowed for pay_7OD4HeurTZBWhs (simulated). Escalated to account |
| `pay_9RzcRyJqqZSItf` | 65,000 | REFUND | PENDING_APPROVAL | Refund of ₹65,000 waiting for approval: ₹65,000 is above the auto-refund limit of ₹50,000. |
| `N20440883050` | 140,000 | SPLIT_SIBLINGS | PENDING_APPROVAL | Split proposed. Waiting for the parent or accounts to confirm. |
| `U50918218975` | 75,000 | ESCALATE | ESCALATED | Added to the accounts review queue. |
| `U61385870170` | 85,000 | ESCALATE | ESCALATED | Added to the accounts review queue. |
| `N88097020356` | 65,000 | ESCALATE | ESCALATED | Added to the accounts review queue. |
| `I79390876033` | 135,000 | SPLIT_SIBLINGS | PENDING_APPROVAL | Split proposed. Waiting for the parent or accounts to confirm. |
| `N48106431298` | 60,000 | ESCALATE | ESCALATED | Added to the accounts review queue. |
| `I30577309313` | 65,000 | ESCALATE | ESCALATED | Added to the accounts review queue. |
| `I63411181212` | 85,000 | ESCALATE | ESCALATED | Added to the accounts review queue. |
| `N24066449081` | 170,000 | SPLIT_SIBLINGS | PENDING_APPROVAL | Split proposed. Waiting for the parent or accounts to confirm. |
| `N85315125163` | 165,000 | SPLIT_SIBLINGS | PENDING_APPROVAL | Split proposed. Waiting for the parent or accounts to confirm. |
| `N11489676746` | 65,000 | ESCALATE | ESCALATED | Added to the accounts review queue. |
| `N03513959255` | 65,000 | ESCALATE | ESCALATED | Added to the accounts review queue. |
| `U78357419432` | 65,000 | ESCALATE | ESCALATED | Added to the accounts review queue. |
| `I13730207050` | 65,000 | ESCALATE | ESCALATED | Added to the accounts review queue. |
| `U25811759566` | 90,000 | ESCALATE | ESCALATED | Added to the accounts review queue. |
| `I11755694796` | 60,000 | ESCALATE | ESCALATED | Added to the accounts review queue. |
| `I54634231374` | 90,000 | ESCALATE | ESCALATED | Added to the accounts review queue. |
| `I73366700558` | 90,000 | ESCALATE | ESCALATED | Added to the accounts review queue. |
| `I63769185726` | 60,000 | ESCALATE | ESCALATED | Added to the accounts review queue. |
| `N46786128893` | 80,000 | ESCALATE | ESCALATED | Added to the accounts review queue. |
| `U00850410985` | 75,000 | ESCALATE | ESCALATED | Added to the accounts review queue. |
| `N49383666944` | 135,000 | SPLIT_SIBLINGS | PENDING_APPROVAL | Split proposed. Waiting for the parent or accounts to confirm. |
| `I57852585463` | 125,000 | SPLIT_SIBLINGS | PENDING_APPROVAL | Split proposed. Waiting for the parent or accounts to confirm. |
