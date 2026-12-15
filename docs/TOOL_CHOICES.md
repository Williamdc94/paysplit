# Tool choices

Every tool, sandbox, platform, language and framework used in PaySplit, and why it was chosen.
The guiding constraints were: money must be exactly right and auditable, the whole stack had to run
on free tiers, and the product had to be finished and correct within a few days rather than large
and fragile.

## Languages

| Tool | Why |
|---|---|
| **Python 3.14** (backend) | Arbitrary-precision integers make kobo arithmetic exact with no overflow concerns; mature ecosystem for web APIs, PDFs and testing; fast to write correct, readable business logic. |
| **TypeScript** (frontend) | Types catch mismatches between the API's response shapes and the UI at build time, which matters when the UI shows money and statuses. |

## Backend

| Tool | Why |
|---|---|
| **Django 6** | Batteries included: ORM with `transaction.atomic()` and `select_for_update()` (the two primitives the money-safety design depends on), migrations, unique and check constraints, an admin for support work, and a secure-by-default settings model. |
| **Django REST Framework** | Serializers give one place to validate every input; built-in throttling (auth, OTP, KYC, name enquiry, PDFs) and per-user permission hooks for strict ownership scoping. |
| **djangorestframework-simplejwt** (+ token blacklist) | Stateless short-lived access tokens suit a separately hosted SPA; refresh-token rotation and blacklisting give real sign-out and "revoke everything on password change". |
| **django-cors-headers** | Restricts browser access to the PaySplit frontend origin only. |
| **django-environ**, **dj-database-url** | All configuration and secrets come from environment variables, parsed with types; one `DATABASE_URL` switches SQLite/Neon. |
| **psycopg 3** | The current PostgreSQL driver for Django; binary wheels, no compiler needed on Windows or Render. |
| **gunicorn** | Standard production WSGI server; threads let webhook responses return quickly while short background work runs. |
| **whitenoise** | Serves the Django admin's static files without a separate CDN or web server. |
| **requests** | Small, explicit HTTP client wrapped in our own `HePaidClient` / `DojahClient` classes with timeouts and typed errors, easy to fake in tests. |
| **reportlab** (+ Pillow) | Generates receipt and statement PDFs in pure Python on the server, with tables, page footers and no headless browser (which would not fit Render's free memory). |
| **Background threads + cron instead of Celery/Redis** | Celery needs a broker and a worker process, neither free on our host. Work runs in a thread after commit, and a protected cron endpoint is the safety net that retries anything unfinished; every step is idempotent, so running twice is harmless. |

## Frontend

| Tool | Why |
|---|---|
| **React 19** | Component model fits a dashboard app with many shared pieces (cards, tables, modals, empty/error states). |
| **Vite** | Fast dev server and build; simple static output for Vercel. |
| **Tailwind CSS v4** | Matching the Figma design quickly and consistently through design tokens (colours, radii) in one place. |
| **TanStack Query** | Server state with caching, loading and error states, retries and invalidation after mutations, so every page handles loading/error/empty the same way. |
| **React Router** | Client-side routing with protected routes and deep links (e.g. a receipt link in an email). |
| **React Hook Form + Zod** | Typed form validation with clear messages, mirroring the backend serializers. |
| **Recharts** | Simple, accessible SVG charts for the Analytics page. |

## Data

| Tool | Why |
|---|---|
| **PostgreSQL on Neon (free)** | Real row locks, unique constraints and triggers (the ledger is made append-only by a database trigger), which the money guarantees rely on. Neon's free tier includes branching, so tests run against a separate `test` branch with the same engine as production. |
| **SQLite** (local development and fast test runs) | Zero setup; the few PostgreSQL-only tests (lock races, ledger trigger) are skipped on SQLite and run on the Neon test branch at the end of each phase. |

## Third-party services (all in test/sandbox mode)

| Service | Why |
|---|---|
| **HePaid** (test mode) | Required by the brief. Provides the dedicated collection wallet per user (with a real Nigerian funding account number), bank list, name enquiry, transfers funded from the user's wallet, wallet statements, and signed webhooks. Its idempotency keys match our "never pay twice" design. |
| **Dojah** (sandbox) | Nigerian KYC provider covering BVN and NIN lookups plus selfie liveness and face match in one API. In the sandbox, lookups return fixed test identities, documented in the README. |
| **ZeptoMail** (HTTP API) | Transactional email built for OTPs and notifications with good deliverability. We use its HTTP API through a small custom Django email backend because Render's free plan blocks outbound SMTP ports. |

## Hosting and operations

| Platform | Why |
|---|---|
| **Render** (free web service) | Runs the Django API from `render.yaml` with HTTPS, auto-deploy from GitHub and environment-variable secrets. Same AWS region as the Neon database. |
| **Vercel** (free) | Static hosting with a global CDN for the Vite build, preview deployments, SPA rewrites and security headers (including a Content Security Policy) via `vercel.json`. |
| **cron-job.org** (free) | Render's free plan has no cron jobs. cron-job.org calls `POST /internal/cron/` every 10 minutes with a secret header to run scheduled splits, poll pay-ins, retry and re-check transfers, retry emails and reconcile daily. Each call also keeps the free instance warm. |
| **GitHub** | One public monorepo; pushes deploy the API (Render) and the web app (Vercel). |

## Testing and quality

| Tool | Why |
|---|---|
| **pytest + pytest-django** | Concise tests with fixtures; covers the split engine, ledger, idempotency, webhooks, transfers, KYC, permissions, emails and PDFs. |
| **Hypothesis** | Property-based tests prove the split invariant (`sum(allocations) + leftover == pay_in`, rounding down, no negative amounts) across thousands of random salaries and rule sets, not just hand-picked examples. |
| **Fake HePaid/Dojah clients** | Deterministic tests of timeouts, 5xx "unknown outcome" responses, failures and reversals without touching real services or money. |
| **Vitest** | Unit tests for the frontend's money formatting/parsing, split preview and API helpers, using the same Vite config. |
| **TypeScript compiler (`tsc`)** | Runs on every build; the build fails on type errors. |

## Design

| Tool | Why |
|---|---|
| **Figma** | The provided "Web App design" is the source of truth for layout, colours and components (the Admin section is out of scope). |
| **Inter** font | Matches the design's clean sans-serif and reads well for numbers. |

## Development environment

| Tool | Why |
|---|---|
| **Windows + PowerShell** | The developer's machine; all commands in the README are PowerShell-compatible. |
| **Claude Code** | AI pair programmer used throughout under the project rules in `CLAUDE.md` (money rules, idempotency, security), with every change tested before commit. |
