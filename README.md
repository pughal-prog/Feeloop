# FeeLoop

**An AI agent that resolves fee payment problems for Indian colleges, from start to finish.**
Razorpay AI Buildathon 2026 · Track 04: AI Finance Controller

![Overview](docs/overview.png)

## The problem

A college collects fees through Razorpay checkout, UPI QR and payment links, NEFT, IMPS and UPI straight into the bank, and cash or DD at the counter. Each channel lands in a different place, and the student fee ledger falls behind:

* A parent is debited, but the webhook is missed, so the portal still says "unpaid" and the parent pays again.
* A NEFT arrives as `UPI/…/RAMESHKUMAR/FEES` with no roll number and sits in suspense.
* A parent pays cash at the counter on Monday and online on Thursday.
* One transfer covers two siblings' fees.
* A late-authorised payment arrives for a fee that's already paid.

Reconciliation tools *find* these. A person in accounts still has to *decide and act*. That last mile is what FeeLoop automates, safely.

## What FeeLoop does

For every rupee that comes in, from every channel:

1. **Identifies the student.** It checks the Razorpay order id, then counter entry, then roll number (cross-checked against the payer's name), then parent phone or email, then a fuzzy name and amount match. An optional AI tie-break handles close calls.
2. **Decides, using the college's own policy.** It replays every payment against each fee in time order. The first money pays the fee, and anything after it is a duplicate or an excess. That's how it catches cash-then-online double payments that no single system can see.
3. **Acts, within limits.** It records the payment and drafts a receipt, captures or deliberately skips a late authorisation, carries a duplicate to next term, refunds through Razorpay, proposes a sibling split, or escalates with evidence.
4. **Proves itself.** Every run can be scored against a labelled dataset, and the results are shown in the app.

## Features

| Area | What you get |
|---|---|
| **Agent** | 12 decision types, a time-ordered replay per fee, and a policy file the accounts head can read |
| **Identification** | Order id, counter entry, roll number with a name cross-check, phone and email (siblings handled), fuzzy names (typos, squashed UPI names), optional LLM tie-break |
| **Sibling transfers** | Detects one transfer covering two children and proposes the split. Nothing is posted until the parent or accounts confirms. |
| **Action queue** | Waiting for approval, With accounts, Failed safely. Bulk approve, reject, and full evidence per payment. |
| **Student ledger** | Every fee, payment, credit and message for one student. Answers "I paid but the system says I didn't" in seconds. |
| **Bank statement import** | Upload a CSV from any bank. It previews each credit with the likely student before anything is saved. |
| **Parent messages** | Receipt, balance, duplicate, refund and split messages, drafted in **English and Tamil**. Phone numbers are masked. Nothing is sent automatically. |
| **Exports** | A Tally-ready journal (Receipt and Payment vouchers) and a payments CSV |
| **Accuracy page** | The benchmark on unseen data, precision and recall per decision, and every error with its evidence |
| **Policy editor** | Refund limit, run budget, confidence bar, receipt deadline, error budget. Unsafe values are rejected. |
| **Audit log** | Every decision, guardrail hold, gateway attempt, approval and rejection |
| **Webhook receiver** | Razorpay `payment.captured` / `order.paid` with HMAC verification and de-duplication |

| | |
|---|---|
| ![Action queue](docs/action_queue.png) | ![Sibling split](docs/sibling_split.png) |
| ![Import](docs/import_statement.png) | ![Accuracy](docs/accuracy.png) |
| ![Student ledger](docs/student_ledger.png) | ![Tamil messages](docs/parent_messages_tamil.png) |

## Why this, and not something else

I checked what exists before building (December 2026):

| Idea | Already exists? | Decision |
|---|---|---|
| Recover missed Razorpay webhooks | Razorpay documents a recovery runbook and Dashboard replay, and auto-refunds a duplicate on an already-paid order. AparHub (early access) targets it too. | Not built |
| Settlement vs ledger reconciliation | HiSaab (another buildathon entry), Razorpay Recon, OneCap | Not built |
| Matching fee payments to students | Edumerge, Collexo, AI Accountant | Used as one step |
| **Deciding and executing the fix across Razorpay + bank + counter** | Fee ERPs leave it to the admin. One ERP's help page tells the admin to adjust or refund these payments by hand. | **FeeLoop** |

## Results

| Dataset | Payments | Decision accuracy | Errors that failed safe | Wrongly refunded | Booked to wrong student |
|---|---|---|---|---|---|
| **10 unseen messy datasets** (`scripts/benchmark.py`, seeds 9001 to 9010) | **3,946** | **99.54%** | **18 of 18** | **₹0** | **₹0** |
| Demo college (seed 42) | 326 | 99.7% | 1 of 1 | ₹0 | ₹0 |

* "Messy" means typos, two-typo names, mistyped roll numbers, initials-only and squashed UPI names, sibling transfers, bank-charge shortfalls, duplicates across channels, over and under payments, and late authorisations.
* **Every error on unseen data failed safe.** FeeLoop sent a payment it could have matched to accounts instead of guessing. No money moved wrongly.
* Throughput: about 9,000 payments per minute end to end on a laptop, including audit writes.
* On the demo college it recorded **₹85.6 lakh** the ledger had missed, cleared **₹56.2 lakh** from suspense, found **₹14 lakh** of duplicate or excess money, and flagged **46 parents** who had been debited more than 5 days earlier without a receipt.

## What broke, and how I fixed it

I tested on fresh held-out data after every change. Three real bugs came out, each fixed, then re-tested on data the agent had never seen:

1. **A mistyped roll number stole another student's payment.** A parent typed 23AD001 instead of 23AD010, and 23AD001 is a different real student. FeeLoop trusted the roll number and carried the money to the wrong child's next term. My own safety metric missed it too, because it only counted recorded amounts. *Fix:* a roll number is trusted only if the payer's name doesn't clearly belong to someone else. The metric now counts carried-forward credit.
2. **Squashed UPI initials and a cascade.** `R MARIMUTHU` arrived as `RMARIMUTHU`, the initials rule didn't fire, and the money went to "Raja Marimuthu's" child. Worse, it made that child's genuine late-authorised payment look like a duplicate. *Fix:* squashed initials count as initials, and a name-only match can never pay a fee that already has a payment identified by stronger evidence.
3. **A part payment equal to the hostel fee.** ₹45,000 of a ₹65,000 tuition fee was booked to the ₹45,000 hostel fee, so the hostel payment made through its own Razorpay order looked like a duplicate and was queued for refund. *Fix:* money with no fee reference goes to fees that are still open first.

Each bug has a regression test in `tests/`.

## Guardrails on every money action

* **Dry run:** decides everything and changes nothing.
* **Idempotency:** the same refund, capture or split never runs twice, even across runs.
* **Live re-check:** each payment is fetched again before refunding, and its refundable balance verified.
* **Limits:** refunds above ₹50,000 and anything past the per-run budget wait for a person.
* **Identity strength:** money never leaves on a name-only or AI match. Sibling splits always need confirmation.
* **Late authorisations:** never captured for a fee that's already paid. Razorpay auto-refunds them, and no gateway fee is charged.
* **Retries and stopping rule:** transient gateway errors are retried with backoff. A permanent error fails the payment safely and escalates it. Too many errors halt the run.
* **Test keys only:** the Razorpay adapter refuses `rzp_live_` keys.

The demo deliberately injects one gateway timeout (retried, then succeeds) and one permanent capture error (fails safely).

## Where AI is used

* **Fuzzy identification** (rapidfuzz) handles mangled bank narrations and typos.
* **LLM tie-break** (Anthropic API, optional) only runs when two students score close. It must pick one of the candidates it's given or say none, its answer is validated, and it can never trigger a refund.
* **Rules decide money.** Every money action is explainable from `policy.json` and the evidence shown in the app.
* The reported numbers are without the LLM (no API key in the build environment).

## Architecture

```mermaid
flowchart LR
  A[Razorpay payments<br/>orders, QR, links] --> N[Normalise to receipts]
  B[Bank statement CSV<br/>NEFT / IMPS / UPI] --> N
  C[Fee counter<br/>cash, DD] --> N
  L[(College fee ledger)] --> R
  N --> I[Identify student<br/>order id, roll no + name check,<br/>phone, fuzzy, AI tie-break,<br/>sibling detection]
  I --> R[Resolve per fee<br/>time-ordered replay + policy.json<br/>strong evidence beats soft]
  R --> G{Guardrails<br/>idempotency, limits,<br/>identity strength, live re-check}
  G -->|safe| X[Execute<br/>record, capture, carry forward,<br/>Razorpay refund]
  G -->|hold| H[Action queue<br/>approve or reject]
  R -->|unsure| E[Accounts, with evidence]
  X --> O[(Audit log, parent messages EN + TA,<br/>Tally journal)]
  H --> O
  E --> O
  W[Razorpay webhook<br/>HMAC verified, de-duplicated] --> L
```

The webhook endpoint is the normal path. FeeLoop's run is the safety net for everything the webhook and the ERP miss.

## Run it (Windows)

```bat
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt

python scripts\generate_data.py      :: demo college (260 students, messy cases)
python -m pytest -q                  :: 12 tests
uvicorn feeloop.api:app --port 8000  :: open http://localhost:8000
```

Other scripts: `python scripts\evaluate.py` (score the current data), `python scripts\benchmark.py --seeds 9001 9002 9003 9004 9005 9006 9007 9008 9009 9010` (unseen benchmark), `python scripts\run_agent.py --dry-run` (command line run).

On macOS or Linux, use `source .venv/bin/activate` and forward slashes.

### Demo in 2 minutes

1. Click **Run FeeLoop**. The overview shows what the ledger missed, what was cleared from suspense, and the duplicates found.
2. **Action queue**, Waiting for approval: open a sibling transfer and click **Confirm split**. Open a refund and approve it. The timeline shows the hold, the approval, the gateway call and the refund id.
3. **With accounts:** open an unidentified NEFT to see the evidence and the closest students.
4. **Import statement**, then **Use the sample statement**: preview the likely students, then add them and run.
5. **Students:** look up a roll number. **Parent messages:** switch to தமிழ். **Accuracy:** the unseen-data benchmark.
6. Click **Run FeeLoop** again. Approved refunds show "not repeated", which is idempotency in action.

### Razorpay test mode

Copy `.env.example` to `.env`, set `FEELOOP_GATEWAY=razorpay` and your `rzp_test_` keys. The adapter uses `GET /payments/{id}`, `POST /payments/{id}/capture` and `POST /payments/{id}/refund`. Point a test-mode webhook (`payment.captured`, `order.paid`) at `/webhooks/razorpay` through a tunnel such as ngrok, with the same secret as `RAZORPAY_WEBHOOK_SECRET`.

### Optional AI tie-break

Set `ANTHROPIC_API_KEY` in `.env`, then run `python scripts\evaluate.py --llm`.

## Project layout

```
feeloop/
  loaders.py    normalise Razorpay, bank narrations, counter receipts
  identify.py   who paid: strong signals, roll check, fuzzy, initials rule, siblings, AI tie-break
  resolve.py    what to do: time-ordered replay per fee, strong-beats-soft, policy
  executor.py   do it safely: guardrails, idempotency, retries, stopping rule
  messages.py   parent messages in English and Tamil
  gateway.py    MockGateway (offline) and RazorpayGateway (test mode)
  agent.py      one run end to end + summary
  api.py        API: runs, queue, approvals, students, import, exports, policy, accuracy, webhook
  static/       the dashboard (no build step)
scripts/        generate_data, evaluate, benchmark, run_agent
reports/        eval_report.md, eval_report_heldout.md, benchmark.json
tests/          12 tests: guardrails, idempotency, failures, the three bugs, import, policy
policy.json     the college's rules
```

## Limitations

* All data is synthetic. Real bank statements vary by bank. The CSV importer handles the common column names, and the narration parser covers the usual NEFT, IMPS and UPI formats.
* Parent messages are drafted, not sent. Connecting a WhatsApp Business or SMS provider is the next step.
* Small bank-charge shortfalls (₹15 to ₹50) are recorded as part payments with a balance reminder. A write-off threshold would be a sensible policy option.
* The LLM tie-break is implemented and validated, but untested with a live key here.
