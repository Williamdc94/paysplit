# PaySplit

PaySplit splits your salary automatically. Each verified user gets a dedicated collection account
(a HePaid wallet). When salary lands in it, PaySplit runs the user's split rules once for that pay
cycle: fixed amounts or percentages go to internal savings wallets or are paid out to beneficiaries'
bank accounts, in the user's priority order. Whatever is not allocated stays in the collection
account.

Example: a salary of ₦600,000 with rules "10% to Emergency, ₦100,000 to Mum, ₦50,000 to Brother,
₦200,000 to Savings" allocates ₦60,000 + ₦100,000 + ₦50,000 + ₦200,000 = ₦410,000 and leaves
₦190,000 unallocated. This exact run was done end to end on the live site in HePaid test mode.

Built for the Talent Nation Full Stack Engineer assessment.

## Live URLs

| | URL |
|---|---|
| Web app | https://frontend-xi-smoky-24.vercel.app |
| API | https://paysplit-api-qxj4.onrender.com (health: `/api/health/`) |
| HePaid webhook endpoint | https://paysplit-api-qxj4.onrender.com/webhooks/hepaid/ |
| Demo video | https://youtu.be/mRIqLaTPkO4 |

The API runs on Render's free plan and sleeps when idle; the first request after a quiet spell can
take up to a minute.

**Sandbox test identity for KYC** (Dojah sandbox checks the profile against a fixed test person):
BVN `22222222222` with name **John Adamu**, date of birth **1 May 2000**; or NIN `70123456789`
with **John Musa**, **1 January 1982**. Beneficiary accounts that pass HePaid's test-mode name
enquiry: Access Bank (044) `0123456789` and `0690000032`.

## Features

- Sign up, sign in, email verification by 6-digit code (sent through ZeptoMail), password change,
  JWT sessions with rotating, revocable refresh tokens.
- KYC in three steps: profile basics, BVN or NIN lookup (name and date of birth must match the
  record), and a selfie liveness + face match. Only a masked ID number, the provider reference and
  the result are stored; never the raw BVN/NIN or the selfie.
- Unverified users can set up wallets, beneficiaries and rules but cannot move money.
- A dedicated collection account per verified user (HePaid wallet), shown with bank and account
  number so the employer can pay salary into it. We never debit a user's external bank account.
- Savings wallets (with optional targets), beneficiaries (bank accounts verified by name enquiry
  before saving), and split rules (fixed or percentage, active/paused, priority order) with a live
  preview against the expected salary.
- The split runs automatically when salary arrives, on the pay day via the scheduler, or manually
  with "Split now"; it never runs twice for the same month.
- Dashboard, transactions with filters, per-transaction receipts (web and PDF), statement PDFs for
  any date range up to a year, analytics, and a setup checklist.
- In-app notifications and emails for: salary received, split completed, transfer failed, KYC result.

## Architecture

```
React + Vite (Vercel)  ──HTTPS/JWT──>  Django + DRF (Render)  ──>  PostgreSQL (Neon)
                                            │   ▲
                       HePaid API (wallets, │   │ webhooks (HMAC-signed)
                       transfers, banks)  <─┘   │
                       Dojah API (KYC)          │
                       ZeptoMail API (email)    │
                                                │
                     cron-job.org ──every 10 min──> POST /internal/cron/  (X-Cron-Secret)
```

Monorepo layout:

```
backend/    Django project (apps below)
frontend/   React app
docs/       PLAN.md, TOOL_CHOICES.md, DEMO_SCRIPT.md
render.yaml Render blueprint for the API
```

Backend apps (business logic lives in each app's `services.py` / client modules, not in views):

| App | Responsibility |
|---|---|
| `accounts` | Users, email OTP verification, JWT auth, profile |
| `kyc` | Dojah client, 3-step verification, masked identity storage |
| `payments` | HePaid client, collection accounts, webhooks, transfers, pay-in polling, cron, reconciliation |
| `wallets` | Savings wallets |
| `beneficiaries` | Beneficiaries with name enquiry |
| `rules` | Split rules, preview, reorder |
| `splits` | Pay cycles, the split engine, activity feed, receipts/statements (PDF), analytics |
| `ledger` | Double-entry, append-only ledger and balances |
| `notifications` | In-app notifications and their emails |
| `core` | Shared models, money helpers, background tasks, email backend, error format |

There is no Celery/Redis (not free on our host). Work that must not block a request runs in a
short-lived background thread after the database commit, and the cron endpoint is the safety net
that finishes anything a thread did not (retries transfers, re-checks stuck ones, retries emails).

## How money is kept safe

**Integer kobo everywhere.** All amounts are integer kobo (`BigIntegerField`); no floats or decimals
in money paths. Percentages are stored in basis points and the allocation is rounded **down** to the
kobo. Naira formatting happens only for display.

**The split engine** (`splits/engine.py`, pure functions) processes active rules in priority order.
If the remaining money cannot fully cover a rule, that allocation is `skipped_insufficient_funds`
(never part-paid) and processing continues. Leftover, including rounding remainders, stays in the
collection account. The invariant `sum(allocations) + leftover == pay_in_amount` is asserted in code
and tested, including with property-based tests (Hypothesis).

**Double-entry ledger.** Every money movement is a `LedgerTransaction` with balanced debit/credit
`LedgerEntry` rows, written inside `transaction.atomic()`. The ledger is append-only (enforced by a
PostgreSQL trigger and by the model layer); corrections are new entries. Balances are derived from
entries. Transfer fees are their own entries, never netted. Each user has a collection account,
one account per savings wallet, an in-transit account, a fees account and an external account per
beneficiary.

**Never split twice.** A pay cycle is unique on `(user, cycle_key)` (e.g. `2026-12`). Every trigger
(pay-in webhook, pay-in poll, scheduled run, "Split now") goes through one function that takes a
row lock (`select_for_update`) and returns early if the cycle already ran.

**Never pay twice.** Each allocation has a deterministic reference, `ps-{cycle}-{position}`, used as
both the HePaid transfer `reference` and the `Idempotency-Key`. Sending is guarded by a row lock.
On a timeout or 5xx the outcome is unknown, so before any retry we look the transfer up with
"Get transfer"; a retry always reuses the same reference. Failed or reversed transfers return the
money (and reserved fee) to the unallocated balance with new ledger entries, and the user is told.

**Webhooks and polling.** HePaid webhooks are verified with HMAC-SHA256 over `"{t}.{raw_body}"`
(constant-time compare, 5-minute window), stored, deduplicated on `HePaid-Event-Id`, answered with
200, then processed. Because webhook registration may not be available, the cron job also polls each
wallet's statement for new credits; both paths share one idempotent `ingest_pay_in`, deduplicated on
the HePaid reference, so a pay-in is recorded once however it arrives.

**Reconciliation.** Once a day the cron job compares our ledger with HePaid's wallet balance
(collection + savings + in-transit) and records `matched` or flags a mismatch.

## Security and privacy

- Every queryset is scoped to `request.user`; IDs from the client are checked for ownership.
- All input is validated by serializers. Auth, OTP, KYC, name-enquiry and PDF endpoints are throttled.
- Secrets come only from environment variables; none are committed or logged. The HePaid secret key
  stays on the server.
- CORS is limited to the frontend URL. Production uses secure cookies/headers, HSTS and a CSP on the
  frontend (`frontend/vercel.json`).
- The cron endpoint requires `X-Cron-Secret`, compared in constant time.
- Only masked BVN/NIN is stored. Emails, receipts and statements mask account numbers to the last 4
  digits and never include BVN/NIN.
- The 15-minute access token is kept only in memory. The refresh token (in localStorage) rotates
  on every use, the old one is blacklisted, and all of a user's refresh tokens are revoked on
  sign-out or password change.

## Running locally (Windows PowerShell)

Prerequisites: Python 3.14, Node.js 22+.

**Backend**

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
Copy-Item .env.example .env      # then fill in the values you have
python manage.py migrate
python manage.py runserver 8000
```

With `DEBUG=True` and no `DATABASE_URL`, the backend uses SQLite. With `DEBUG=True` and neither
`EMAIL_HOST` nor `ZEPTOMAIL_API_TOKEN` set, emails (including verification codes) are printed to
the console instead of being sent.

**Frontend**

```powershell
cd frontend
npm install
Copy-Item .env.example .env      # VITE_API_URL=http://localhost:8000
npm run dev                      # http://localhost:5173
```

**Test-mode pay-in.** HePaid test mode cannot receive a real bank transfer, so an admin-only command
credits a wallet with HePaid test money (it refuses unless HePaid reports a Test-mode balance, and
is a dry run unless `--confirm` is given; reusing `--reference` never credits twice):

```powershell
python manage.py send_test_credit --email user@example.com --amount 600000 --reference pstest-001 --confirm --poll-now
```

## Environment variables

Backend (`backend/.env.example`):

| Variable | Purpose |
|---|---|
| `DJANGO_SECRET_KEY`, `DEBUG`, `ALLOWED_HOSTS`, `NUM_PROXIES` | Django core settings |
| `DATABASE_URL` | PostgreSQL (Neon) connection string; SQLite if empty in DEBUG |
| `TEST_DATABASE_URL` | Neon test branch, used only when tests run with `TEST_DB=neon` |
| `CORS_ALLOWED_ORIGINS`, `FRONTEND_URL` | Allowed frontend origin(s); base URL for links in emails |
| `HEPAID_BASE_URL`, `HEPAID_SECRET_KEY`, `HEPAID_WEBHOOK_SECRET` | HePaid API and webhook signing secret (webhooks are rejected until it is set) |
| `DOJAH_BASE_URL`, `DOJAH_APP_ID`, `DOJAH_SECRET_KEY` | Dojah KYC |
| `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `EMAIL_USE_TLS`, `DEFAULT_FROM_EMAIL` | ZeptoMail sender details |
| `ZEPTOMAIL_API_TOKEN` | ZeptoMail HTTP API token (falls back to `EMAIL_HOST_PASSWORD`) |
| `CRON_SECRET` | Shared secret for `POST /internal/cron/`; empty disables cron |

Frontend (`frontend/.env.example`): `VITE_API_URL` (API base URL), optional `VITE_TEST_MODE`
(`false` hides the sandbox hints on the KYC screens).

## Tests

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -q                 # SQLite: 312 passed, 5 skipped
$env:TEST_DB="neon"; .\.venv\Scripts\python.exe -m pytest -q --reuse-db   # adds the PostgreSQL-only tests

cd ..\frontend
npm test                                                # Vitest
npm run build                                           # type-check + production build
```

The 5 tests skipped on SQLite need PostgreSQL (row-lock races and the append-only ledger trigger);
they run on the Neon test branch. Coverage includes the split engine (the ₦600,000 example,
rounding, insufficient funds, property-based invariants), double-run protection under concurrency,
webhook signature verification and deduplication, transfer retry safety (unknown outcomes, same
reference), pay-in polling alongside webhooks, ledger balance and append-only rules, KYC flows,
ownership checks, notification emails and PDF documents.

## Deployment

- **API**: Render web service from `render.yaml` (root `backend/`). Migrations run at start.
  Secrets are set in the Render dashboard.
- **Frontend**: Vercel project with root `frontend/`, framework Vite, env `VITE_API_URL`.
  `vercel.json` adds the SPA rewrite and security headers.
- **Database**: Neon PostgreSQL (main branch for production, a separate branch for tests).
- **Scheduler**: cron-job.org calls `POST /internal/cron/` every 10 minutes with `X-Cron-Secret`.

## Known limitations

- HePaid and Dojah run in test/sandbox mode. Sandbox KYC matches against fixed test people (see
  above); HePaid test mode only resolves a few test bank accounts.
- Webhook delivery depends on registering the URL in the HePaid console; until then pay-ins and
  transfer results arrive through cron polling (within 10 minutes).
- The free Render instance sleeps when idle, so the first request can be slow.
- Out of scope by the brief: the Admin section of the Figma design.
