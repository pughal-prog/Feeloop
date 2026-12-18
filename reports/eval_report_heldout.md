# FeeLoop evaluation report

Receipts scored: **381**  
Decision accuracy: **100.0%**  
Identification accuracy (where the student is knowable): **100.0%**  
Soft (fuzzy or LLM) matches: 32/32 correct  
Throughput: **9,227 receipts/min** (end to end, incl. audit writes)

## Money safety

- Wrongly refunded: ₹0
- Posted to the wrong student: ₹0
- Duplicates missed: ₹0

## Money found

- Recorded that the ERP had missed: ₹9,474,710
- Cleared from suspense (bank/QR money with no order id): ₹6,399,710
- Duplicate or excess money found: ₹2,449,500
- Parents debited with no receipt beyond the SLA: 43

## Per action

| Action | Support | Precision | Recall |
|---|---|---|---|
| NO_ACTION | 189 | 1.0 | 1.0 |
| RECORD | 105 | 1.0 | 1.0 |
| RECORD_PARTIAL | 15 | 1.0 | 1.0 |
| CAPTURE_AND_RECORD | 5 | 1.0 | 1.0 |
| LET_AUTO_REFUND | 11 | 1.0 | 1.0 |
| ADJUST | 14 | 1.0 | 1.0 |
| REFUND | 7 | 1.0 | 1.0 |
| RECORD_AND_ADJUST_EXCESS | 5 | 1.0 | 1.0 |
| RECORD_AND_REFUND_EXCESS | 3 | 1.0 | 1.0 |
| SPLIT_SIBLINGS | 11 | 1.0 | 1.0 |
| ESCALATE | 16 | 1.0 | 1.0 |

## By scenario

| Scenario | Correct / Total |
|---|---|
| ambiguous_name | 4/4 |
| bank_charges | 8/8 |
| bank_name | 9/9 |
| bank_roll | 18/18 |
| clean_counter | 15/15 |
| clean_online | 80/80 |
| dup_counter_online | 30/30 |
| dup_online_twice | 12/12 |
| failed_then_success | 16/16 |
| hostel_clean | 48/48 |
| hostel_missed_webhook | 16/16 |
| initials_name | 8/8 |
| late_auth_paid | 22/22 |
| late_auth_unpaid | 5/5 |
| missed_webhook | 25/25 |
| overpay_bank | 1/1 |
| overpay_link | 7/7 |
| qr_name | 7/7 |
| qr_phone | 8/8 |
| roll_typo | 14/14 |
| sibling_combined | 11/11 |
| two_typos | 6/6 |
| underpay | 7/7 |
| unidentifiable | 4/4 |

## Errors (0)

None on this dataset.

## Unresolved exceptions left for humans (35)

| Ref | ₹ | Action | Status | Why |
|---|---|---|---|---|
| `pay_xmuY1wo8dyzRcQ` | 90,000 | REFUND | PENDING_APPROVAL | Refund of ₹90,000 waiting for approval: ₹90,000 is above the auto-refund limit of ₹50,000. |
| `pay_C1HXWs7bVahclI` | 85,000 | REFUND | PENDING_APPROVAL | Refund of ₹85,000 waiting for approval: ₹85,000 is above the auto-refund limit of ₹50,000. |
| `pay_94tVnvdWnZLYQl` | 60,000 | CAPTURE_AND_RECORD | FAILED | Gateway error: BAD_REQUEST_ERROR: capture not allowed for pay_94tVnvdWnZLYQl (simulated). Escalated to account |
| `pay_qlUwmesEvVCaat` | 75,000 | REFUND | PENDING_APPROVAL | Refund of ₹75,000 waiting for approval: ₹75,000 is above the auto-refund limit of ₹50,000. |
| `pay_xUHb6ogx4BWutd` | 85,000 | REFUND | PENDING_APPROVAL | Refund of ₹85,000 waiting for approval: ₹85,000 is above the auto-refund limit of ₹50,000. |
| `pay_xPYazFZe8ufxeu` | 90,000 | REFUND | PENDING_APPROVAL | Refund of ₹90,000 waiting for approval: ₹90,000 is above the auto-refund limit of ₹50,000. |
| `pay_EtLXcWlIJlRpLa` | 75,000 | REFUND | PENDING_APPROVAL | Refund of ₹75,000 waiting for approval: ₹75,000 is above the auto-refund limit of ₹50,000. |
| `pay_dAbHwbiG3pxM2L` | 80,000 | REFUND | PENDING_APPROVAL | Refund of ₹80,000 waiting for approval: ₹80,000 is above the auto-refund limit of ₹50,000. |
| `I08230127398` | 85,000 | ESCALATE | ESCALATED | Added to the accounts review queue. |
| `N49167421217` | 145,000 | SPLIT_SIBLINGS | PENDING_APPROVAL | Split proposed. Waiting for the parent or accounts to confirm. |
| `U40514709730` | 90,000 | ESCALATE | ESCALATED | Added to the accounts review queue. |
| `I15781760175` | 165,000 | SPLIT_SIBLINGS | PENDING_APPROVAL | Split proposed. Waiting for the parent or accounts to confirm. |
| `N37750512283` | 85,000 | ESCALATE | ESCALATED | Added to the accounts review queue. |
| `N35747082478` | 150,000 | SPLIT_SIBLINGS | PENDING_APPROVAL | Split proposed. Waiting for the parent or accounts to confirm. |
| `U37415627005` | 75,000 | ESCALATE | ESCALATED | Added to the accounts review queue. |
| `I42353748578` | 60,000 | ESCALATE | ESCALATED | Added to the accounts review queue. |
| `N20502944275` | 90,000 | ESCALATE | ESCALATED | Added to the accounts review queue. |
| `U53596667611` | 80,000 | ESCALATE | ESCALATED | Added to the accounts review queue. |
| `U89918332761` | 150,000 | SPLIT_SIBLINGS | PENDING_APPROVAL | Split proposed. Waiting for the parent or accounts to confirm. |
| `I99466125848` | 150,000 | SPLIT_SIBLINGS | PENDING_APPROVAL | Split proposed. Waiting for the parent or accounts to confirm. |
| `I60325821463` | 150,000 | SPLIT_SIBLINGS | PENDING_APPROVAL | Split proposed. Waiting for the parent or accounts to confirm. |
| `I19999979941` | 180,000 | SPLIT_SIBLINGS | PENDING_APPROVAL | Split proposed. Waiting for the parent or accounts to confirm. |
| `I66748843612` | 65,000 | ESCALATE | ESCALATED | Added to the accounts review queue. |
| `N86979321173` | 150,000 | SPLIT_SIBLINGS | PENDING_APPROVAL | Split proposed. Waiting for the parent or accounts to confirm. |
| `U47781364233` | 60,000 | ESCALATE | ESCALATED | Added to the accounts review queue. |
| `U21174284610` | 85,000 | ESCALATE | ESCALATED | Added to the accounts review queue. |
| `I82486761773` | 65,000 | ESCALATE | ESCALATED | Added to the accounts review queue. |
| `N88866385141` | 60,000 | ESCALATE | ESCALATED | Added to the accounts review queue. |
| `I25327118022` | 75,000 | ESCALATE | ESCALATED | Added to the accounts review queue. |
| `U41111558407` | 145,000 | SPLIT_SIBLINGS | PENDING_APPROVAL | Split proposed. Waiting for the parent or accounts to confirm. |
| `I29197290493` | 140,000 | SPLIT_SIBLINGS | PENDING_APPROVAL | Split proposed. Waiting for the parent or accounts to confirm. |
| `I44997580085` | 135,000 | SPLIT_SIBLINGS | PENDING_APPROVAL | Split proposed. Waiting for the parent or accounts to confirm. |
| `N98078871510` | 65,000 | ESCALATE | ESCALATED | Added to the accounts review queue. |
| `U73842664261` | 85,000 | ESCALATE | ESCALATED | Added to the accounts review queue. |
| `I84568998651` | 75,000 | ESCALATE | ESCALATED | Added to the accounts review queue. |
