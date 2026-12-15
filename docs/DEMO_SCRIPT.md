# PaySplit demo script (3–5 minutes)

Target length: about 4 minutes. Spoken lines are in quotes; actions are in brackets.

## Before recording

- Open the live web app and wake the API (load `/api/health/` once; the free instance sleeps).
- Have two browser tabs: a **fresh account** that is mid-signup, and the **demo account** (John Adamu,
  KYC verified) with wallets, two beneficiaries and four rules: 10% Emergency, ₦100,000 Mum,
  ₦50,000 Brother, ₦200,000 Savings. Expected salary set to ₦600,000.
- Have the verification email inbox open in a third tab.
- Prepare the test salary credit so it can be sent during the recording:
  `python manage.py send_test_credit --email <demo email> --amount 600000 --reference pstest-demo-001 --confirm --poll-now`
  (HePaid **test money** only; the command refuses to run against a live-mode balance).
  Or record the credit beforehand and show the results.

## 1. What it is (0:00–0:20)

"PaySplit splits your salary automatically. You get a dedicated account, your salary lands there,
and your rules move it into savings wallets and pay the people you support, the same way every
month, and never twice."

[Landing page, scroll once.]

## 2. Sign up and verification (0:20–0:50)

[Fresh account tab: sign up form, then the 6-digit code screen. Show the email that arrived.]

"Sign-up is verified with a one-time code sent by email. Then KYC: before any money can move, the
user verifies a BVN or NIN and takes a selfie for liveness and face match."

[Click through KYC step 1 and show step 2 briefly; no need to finish.]

"Only a masked ID number and the provider's result are stored, never the raw BVN or the selfie.
Unverified users can still set everything up; they just can't move money."

## 3. Setup: account, destinations, rules (0:50–1:50)

[Switch to the demo account. Dashboard: point at the salary account card.]

"After KYC, each user gets their own collection account from HePaid, with a real account number to
give their employer."

[Destinations → Wallets tab, then Beneficiaries tab. Open "Add beneficiary" and enter Access Bank,
0123456789.]

"Beneficiaries are checked by name enquiry before saving, so we always pay the right person."

[Cancel. Split Rules page.]

"Rules can be fixed amounts or percentages, they run in priority order, and the preview shows
exactly what a ₦600,000 salary does: ₦410,000 allocated, ₦190,000 left in the account."

[Click "Add New Rule" to show the Create Split Rule popup and its live preview, then close it.]

## 4. Salary arrives and the split runs (1:50–2:50)

[Run the prepared test credit, or show it already received. Refresh the dashboard.]

"Here a ₦600,000 test salary lands. The pay-in is recorded once, whether it arrives by webhook or
by our polling job, and it triggers this month's split, exactly once."

[Dashboard: balances, latest split. Transactions page: salary received, 2 wallet moves, 2 transfers.]

"Savings moves settle instantly. The two bank transfers go out through HePaid from the user's own
wallet, each with a fixed reference that doubles as its idempotency key, so a retry can never pay
Mum twice. If a transfer times out, we look it up before doing anything else."

[Open the bell: "Salary received", "Your December 2026 split is done". Mention the matching emails.]

## 5. Records: receipts, statements, ledger (2:50–3:40)

[Open the ₦100,000 Mum transfer receipt. Click "Download PDF" and show it.]

"Every movement has a receipt, on screen and as a PDF, with account numbers masked."

[Transactions → "Download statement" for this month; open the PDF.]

"The statement comes straight from a double-entry, append-only ledger: opening balance, plus money
in, minus money out, equals closing balance, and the code asserts that. Fees are separate lines,
never hidden. Every day we also reconcile our ledger against HePaid's wallet balance."

## 6. Safety summary and close (3:40–4:10)

[Analytics page briefly, then Settings.]

"To recap the guarantees: all money is integer kobo, percentages round down, and allocations plus
leftover always equal the salary, which is property-tested. One split per pay cycle is enforced by a
database constraint and a row lock. Transfers are idempotent and checked before any retry. Webhooks
are signature-verified and de-duplicated. Every data query is scoped to the signed-in user, and
secrets live only in environment variables."

"That's PaySplit: set your rules once and your salary splits itself, correctly, every month."
