# 5-minute pitch video plan

**0:00 to 0:35, the problem (talk over the Overview page).**
"Admission week at a Chennai engineering college. Fees come in through Razorpay, UPI QR, NEFT and the cash counter. Parents pay twice because the screen said pending. NEFT narrations say RAMES KUMAR FEES. Accounts spends days matching it all, and money sits in suspense."

**0:35 to 1:00, why this gap.** Show the README's "Why this" table. Recovery and matching tools exist. Nobody automates the decision and the action, and Razorpay alone can't see a cash-then-online double payment.

**1:00 to 3:00, live demo.**
1. Run FeeLoop: 326 payments in about 2 seconds. Read the four numbers and the receipt-deadline banner.
2. Action queue: confirm a sibling split, then approve a refund. Open the timeline: hold, approval, gateway call, refund id.
3. With accounts: an unidentified NEFT with its closest students. "It doesn't guess."
4. Import statement with the sample file: likely students before anything is saved. Add and run.
5. Students: a parent says "I paid". Show the ledger. Parent messages: switch to Tamil.
6. Run again: "Already refunded earlier; not repeated."

**3:00 to 4:00, proof.** Accuracy page: 99.54% on 3,946 payments from 10 unseen messy datasets, 18 of 18 errors failed safe, ₹0 wrongly refunded, ₹0 booked to the wrong student.

**4:00 to 4:45, what broke.** The three bugs the held-out tests caught: the mistyped roll number, the squashed UPI initials cascade, and the part payment that matched the hostel fee. Each has a fix and a regression test.

**4:45 to 5:00, close.** "FeeLoop doesn't replace the accounts team. It turns days of matching into a 15-minute approval queue, and it never moves money it isn't sure about."
