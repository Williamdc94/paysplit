# PaySplit demo script (3–5 minutes)

Target length: about 4 minutes 45 seconds. Spoken lines are in quotes; actions are in brackets.
Button and field names below match the app's current labels.

## Before recording

- **A fresh demo account is created on camera**, with email `wdc4477+demo@gmail.com` (a Gmail
  plus-address, so the codes and notifications arrive in the normal inbox). Details to enter:
  name **John Musa**, date of birth **1 January 1982**, NIN **70123456789** (the Dojah sandbox test
  identity for that NIN).
- **Why a fresh account:** John Adamu's December split has already run. A second credit to that
  account would correctly **not** split again (one split per pay cycle): the money would simply be
  recorded and stay unallocated. That proves the guarantee, but it makes a poor walkthrough, so the
  demo uses a new account.
- Wake the API by opening https://paysplit-api-qxj4.onrender.com/api/health/ (the free instance
  sleeps when idle).
- Open these tabs:
  1. the live site, signed out: https://frontend-xi-smoky-24.vercel.app
  2. the Gmail inbox
  3. the landing page
- Have PowerShell open in the `backend` folder, ready to run (HePaid **TEST money only**; the command
  refuses unless HePaid reports Test mode, and is a dry run without `--confirm`):

  ```powershell
  .\.venv\Scripts\python.exe manage.py send_test_credit --email wdc4477+demo@gmail.com --amount 600000 --reference pstest-demo-001 --confirm --poll-now
  ```

  `--amount` is in naira. Use a **new `--reference` for every take** (`pstest-demo-002`, …): reusing
  a reference never credits twice, so a retake with the same one would show no new salary.
- Allow a camera for the selfie step and check the lighting.

## 1. Intro (0:00–0:20)

[Landing page. Scroll once, slowly.]

"PaySplit splits your salary automatically. You get a dedicated account, your salary lands there,
and your rules move it into savings wallets and pay the people you support, every month, and never
twice."

## 2. Sign up and email code (0:20–0:50)

[Click "Create an account". Enter John Musa, `wdc4477+demo@gmail.com` and a password. Submit.]

"Sign-up starts with email verification."

[Switch to Gmail, open the PaySplit email, copy the 6-digit code, paste it on "Please check your
email".]

"A one-time code proves the email address is real before the account can be used."

## 3. KYC (0:50–1:35)

[On "Complete KYC": **Profile Basics** with first name John, last name Musa, date of birth
1 January 1982, phone number, then "Continue".]

"Before any money can move, the user verifies their identity."

[**Identity Verification**: "Nigeria Identity", verification method NIN, enter 70123456789, then
"Verify NIN".]

"We look up the NIN with Dojah and check that the name and date of birth match. We store only a
masked number and the result, never the full NIN."

[**Biometrics Liveness**: "Capture", then "Submit selfie". "Identity approved" appears; click
"Continue". On the Dashboard, point at the salary account card with its bank and account number.]

"A liveness check and face match finish the KYC, and the selfie is never stored. Once verified,
PaySplit opens a dedicated collection account with HePaid. This is the account number you give
your employer."

## 4. Wallets and beneficiaries (1:35–2:20)

[Destinations → **Wallets** tab → "Create Wallet": "Emergency Fund", category Emergency, then
"Create wallet". Repeat for "Savings", category Savings.]

"Wallets are internal savings pots, with an optional target."

[**Beneficiaries** tab → "Add beneficiary" opens "Add Recipient/Beneficiary". Bank name Access
Bank, account number 0123456789. Wait for "Checking account with the bank…" and the resolved name.
"Name you'll recognise": Mum. "Save". Repeat for Brother with Access Bank 0690000032.]

"Every beneficiary is checked by name enquiry with the bank before it's saved, so we always pay the
right account. The bank's account name appears here; the nickname is just for us."

## 5. Split rules (2:20–3:05)

[Split Rules page. In "Monthly Salary Baseline", click Edit, enter 600,000 and save.]

[Click "Add New Rule" to open "Create Split Rule". Name "Emergency", "Move to Wallet", Emergency
Fund, "Percentage (%)" 10, then "Activate Split Rule". Add the other three quickly:
₦100,000 to Mum ("Send to Beneficiary", "Fix Amount (₦)"), ₦50,000 to Brother, ₦200,000 to Savings.]

"Rules can be fixed amounts or percentages, and they run in priority order. Percentages round down
to the kobo."

[Point at the summary: "Total Allocated" ₦410,000 and "Spend Account Remainder" ₦190,000.]

"On a ₦600,000 salary that's ₦60,000, ₦100,000, ₦50,000 and ₦200,000: ₦410,000 allocated, and
₦190,000 stays in the account. Allocations plus what's left always equal the salary exactly."

## 6. Salary arrives (3:05–3:55)

[Switch to PowerShell and run the prepared `send_test_credit` command (TEST money). Back to the
browser and refresh the Dashboard.]

"Now ₦600,000 of test salary arrives. The pay-in is recorded once, whether HePaid tells us by
webhook or our scheduled job finds it, and it triggers this month's split."

[Dashboard: balances and the latest split. Transactions: salary received, two wallet moves and two
transfers. Open the bell: "₦600,000.00 received" and "Your December 2026 split is done".]

"There's one split per pay cycle, enforced by a database constraint and a row lock, so a repeated
webhook, the schedule and the 'Split now' button can't split the same month twice. Wallet moves
settle instantly. Bank transfers go out from the user's own wallet with a fixed reference that's
also the idempotency key. If a transfer times out we look it up before trying again, so Mum is
never paid twice. Each of these events also sends an email."

## 7. Receipts, statements and the ledger (3:55–4:25)

[Transactions → open the ₦100,000 transfer to Mum → "Download PDF". Show it.]

"Every movement has a receipt, on screen and as a PDF, with account numbers masked."

[Transactions → "Download statement" for this month. Open the PDF.]

"Statements come straight from a double-entry, append-only ledger. Nothing is ever edited or deleted,
and corrections are new entries. Opening balance plus money in minus money out equals the closing
balance, and the code checks it. Fees are their own lines, and every day we reconcile against
HePaid's balance."

## 8. Close (4:25–4:45)

[Back to the Dashboard.]

"To recap: money is held in whole kobo, splits always add up, each pay cycle splits once, transfers
are safe to retry, webhooks are signed and de-duplicated, every query is scoped to the signed-in
user, and secrets live only on the server. That's PaySplit: set your rules once, and your salary
splits itself, correctly, every month."
