# PaySplit build plan

Work one phase at a time. At the end of each phase: run all tests, list what was built,
list anything that needs the developer (keys, dashboard settings), and stop.

---

## Phase 1: Backend foundation (Sat 12 Dec)
Goal: a working Django API with auth and the core money logic, fully tested, no external providers yet.

Build:
- Django project in `backend/` with DRF, simplejwt, django-cors-headers, dj-database-url,
  python-dotenv (or django-environ), whitenoise, gunicorn. `requirements.txt`.
- Settings read everything from env. `backend/.env.example`. `.gitignore` at repo root.
- Custom user model (email login), profile fields: first/last name, phone, country,
  pay schedule (monthly day-of-month for now), automation enabled flag, `kyc_status`.
- Auth endpoints: register, verify email OTP, login (JWT), refresh, logout, me, change password,
  resend OTP. OTP emails sent through Django SMTP backend (ZeptoMail values from env).
- Models: SavingsWallet (name, category, target_amount), Beneficiary (name, bank_code, bank_name,
  account_number, resolved_account_name, verified flag), SplitRule (destination = wallet OR beneficiary,
  type fixed|percent, value, priority, active), PayCycle (user, cycle_key, pay_in_amount, trigger
  source, status, unique (user, cycle_key)), Allocation, LedgerAccount, LedgerEntry, WebhookEvent,
  Notification.
- CRUD APIs for wallets, beneficiaries (no name enquiry yet), rules, plus `POST /rules/preview/`
  (input amount, output the split without saving).
- Split engine service: pure function computing allocations + leftover; then a `run_split_for_cycle`
  service that locks the cycle, writes allocations and balanced ledger entries in one transaction.
  Savings allocations settle immediately in the ledger. Beneficiary allocations are created as
  `pending_transfer` (actual transfer comes in Phase 2).
- Ledger service with balance queries per account.

Acceptance checks (tests must prove these):
- 600,000 NGN with rules [10%, 100k, 50k, 200k] gives allocations 60k, 100k, 50k, 200k and leftover 190k.
- Percentages round DOWN to the kobo; `sum(allocations) + leftover == pay_in` for random inputs.
- Rule that cannot be covered is `skipped_insufficient_funds`; later rules still run.
- Running the same cycle twice creates nothing the second time.
- Ledger entries always balance (debits == credits) per operation.
- A user cannot read or modify another user's wallets, beneficiaries, rules or cycles.

---

## Phase 2: HePaid + KYC integration (Sun 13 Dec)
- First deploy the backend skeleton to Render + Neon so webhooks have a public HTTPS URL.
- HePaid client: wallets, list banks, resolve account, transfers, get transfer, get wallet, credit wallet.
- Beneficiary creation runs name enquiry and stores the resolved name.
- Dojah KYC flow: profile basics -> BVN/NIN lookup -> selfie match + liveness. On pass: `kyc_status =
  verified`, create the HePaid wallet, store funding account details.
- Disbursement blocked for unverified users (server-side check).
- Webhook endpoint: signature check, dedupe on event id, store, return 200, process.
  `wallet.credited` -> record pay-in in ledger -> trigger split for the current cycle.
  `transfer.*` -> update allocation + ledger (reversal/failed returns money to collection balance).
- Transfers for beneficiary allocations use deterministic references + idempotency keys + `sourceWallet`.
- Cron endpoint `POST /internal/cron/` (secret header): run due scheduled splits, re-check stuck
  transfers via Get transfer, retry safe failures, daily reconciliation.
- Manual "Split now" endpoint using the same locked service.

Acceptance checks:
- A duplicated webhook (same event id) is processed once.
- Bad signature -> 400, nothing stored as processed.
- A retried transfer call with the same reference never creates a second transfer.
- Unverified user gets 403 on split/disburse endpoints.

---

## Phase 3: Frontend (Mon 14 Dec)
- React + Vite + Tailwind in `frontend/`. Match the Figma screens (see CLAUDE.md).
- Auth + OTP, KYC 3-step wizard with webcam selfie, Dashboard, Setup Checklist, Split Rules with
  allocation bar + live preview, Destinations (Wallets / Beneficiaries tabs), Create Wallet,
  Transactions, Receipt, Analytics (simple), Profile & Settings, Notifications.
- Token handling with refresh, protected routes, API error handling.
- Empty, loading and error states on every page. Labels, focus states, keyboard navigation.

---

## Phase 4: Notifications, receipts, polish (Tue 15 Dec)
- In-app notifications + email on: pay-in received, split completed, transfer failed, KYC result.
- Receipt PDF per transaction and statement PDF for a date range (reportlab).
- Deploy frontend to Vercel, set CORS, set HePaid webhook URL, set cron-job.org every 10 minutes.
- Full end-to-end run on the live site; fix bugs; create a demo user with sample data.

---

## Phase 5: Deliverables (Wed 16 Dec)
- `README.md`: what it is, architecture overview, approach to money safety, setup, env vars, how to run
  tests, how to run locally, live URLs.
- `docs/TOOL_CHOICES.md` (REQUIRED by graders): every tool, sandbox, platform, language and framework
  used and why each was chosen.
- `docs/DEMO_SCRIPT.md`: a 3-5 minute walkthrough script for the demo video.
