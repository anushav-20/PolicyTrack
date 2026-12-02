# PolicyTrack – Climate Policy & Bill Monitoring Platform

PolicyTrack is a multi-tenant platform where advocacy organizations, lawmakers' offices and policy teams monitor climate-related bills, build custom watchlists, collaborate on strategy and get notified when legislation moves.

The repository has four parts:

1. **Web app (`/frontend`)**: React + TypeScript with bill search and saved filters, bill pages with team discussion, notes, assignments and reminders, watchlists with CSV/PDF export, a customizable dashboard, a notification centre, team management and notification settings.
2. **Backend API (`/backend/app`)**: Python + FastAPI with JWT auth, organization-level RBAC on every endpoint and an append-only audit log.
3. **Background jobs (`/backend/app/worker.py`)**: **Celery + Redis** for notification fan-out, email delivery with retries, reminders and weekly summaries.
4. **Database (`/backend/db/schema.sql`)**: PostgreSQL with **Row-Level Security** on every workspace table, and two database roles: one for the API and one for background jobs.

> **Stack:** React 19 · TypeScript · Vite · Tailwind CSS · React Router · Recharts · D3 (colour scheme) · Python 3.12 · FastAPI · SQLAlchemy · PostgreSQL 16 (RLS, `tsvector`) · Celery · Redis · ReportLab (PDF) · JWT · bcrypt · Pytest · Playwright · Docker · GitHub Actions · Google Cloud Run

Three ways to run it:

| Mode | What runs | Use it for |
| --- | --- | --- |
| **Docker** (recommended) | PostgreSQL, Redis, API, Celery worker, Celery beat and web app | The full system, exactly as designed |
| **Local, eager tasks** | API with `CELERY_EAGER=true` (no Redis) + `npm run dev` | Quick development; background tasks run inline |
| **Local, full** | API + `celery worker` + `celery beat` + Redis | Working on the background jobs |

> **Data notice:** the bill catalog, legislators and votes are **fictional sample data** created by `backend/app/seed.py` (state codes are real). In production the catalog would come from a legislative data provider through `app/feed.py`.

---

## Contents

- [Why I built this](#why-i-built-this)
- [Screenshots](#screenshots)
- [Features](#features)
- [Roles](#roles)
- [Backend API](#backend-api)
- [How it works](#how-it-works)
- [Architecture](#architecture)
- [State management](#state-management)
- [Getting started](#getting-started)
- [Scripts](#scripts)
- [Testing](#testing)
- [Project structure](#project-structure)
- [Security](#security)
- [Deployment](#deployment)
- [Configuration](#configuration)
- [Extending the project](#extending-the-project)
- [Future improvements](#future-improvements)
- [Further documentation](#further-documentation)

---

## Why I built this

I built PolicyTrack to practise software that external organizations use to do their work together, where getting data isolation right matters most. I wanted it to show:

- **Multi-tenancy that the database enforces**: every workspace table has an RLS policy, so one organization's strategy notes can never appear for another, even through a buggy query.
- **Collaboration features teams expect**: comments, shared notes, assignments with due dates, reminders, shared filters and an activity history.
- **Reliable background work**: notifications fan out across organizations in Celery, emails retry with backoff, and the worker runs under its own narrowly-granted database role.
- **Customization**: each person builds their own dashboard from widgets and charts, and chooses how they want to be notified.
- **Quality you can verify**: tests against a real PostgreSQL, browser tests on desktop and mobile, CI and Docker.

---

## Screenshots

| Customizable dashboard + notification centre | Customize mode |
| --- | --- |
| ![Notifications](docs/screenshots/notifications.png) | ![Customize](docs/screenshots/customize.png) |

| Bill search with multi-select filters and saved filters | Bill page: discussion, notes, assignment, reminders |
| --- | --- |
| ![Bills](docs/screenshots/bills.png) | ![Bill detail](docs/screenshots/bill-detail.png) |

| Watchlist with CSV / PDF export | Team activity history | Notification preferences | Mobile |
| --- | --- | --- | --- |
| ![Watchlist](docs/screenshots/watchlist.png) | ![Activity](docs/screenshots/activity.png) | ![Settings](docs/screenshots/settings.png) | ![Mobile](docs/screenshots/mobile.png) |

---

## Features

| Area | Features |
| --- | --- |
| **Bill tracking** | **Full-text search** over number, title and summary · **multi-select filters** for state, category and status · sponsor search · "only bills on our watchlists" · pagination · bulk-add selected bills to a watchlist · bill pages with sponsors, **status history** and **floor votes** |
| **Organization workspaces** | Organizations with their own watchlists, members and data · **invitations** with 7-day tokens · roles Owner / Admin / Member / Viewer · switch between organizations · data isolated by **PostgreSQL RLS** |
| **Watchlists** | Any number of lists · per-bill **priority** (high / medium / low) and **position** (support / oppose / monitor) · assignee column · **CSV and PDF export** (PDF includes a status summary) |
| **Collaboration** | Team **comments** · one shared **internal note** per bill (talking points, strategy) with last editor · **assign** a bill to a teammate with a due date · personal **reminders** · **activity history** of every create, track, comment, note edit, assignment and export |
| **Customizable dashboards** | Per-user widget layout saved on the server · add, remove and reorder widgets · KPI tiles · **bar or pie charts** of watched bills by status, state or category, optionally scoped to one watchlist · my assignments · recently updated bills · team activity |
| **Saved filters** | Save the current search · keep it private or **share with the team** |
| **Notifications** | **In-app notification centre** with unread count · **email** for status changes and assignments · **weekly summary** every Monday · **reminders** · preferences: in-app on/off, status emails on/off, weekly summary on/off, **high-priority bills only** |
| **Security** | JWT · organization RBAC on every endpoint · role re-read each request · RLS on all workspace and per-user tables · **read-only shared catalog** for the API · append-only audit log · email log visible to admins |

## Roles

| Role | Can |
| --- | --- |
| **Viewer** | Read bills, watchlists, comments, notes and activity · manage own reminders and notification settings |
| **Member** | + create watchlists, add/remove bills, comment, edit notes, assign bills |
| **Admin** | + delete watchlists · invite and manage members below admin · see the email log and audit log |
| **Owner** | + manage admins |

---

## Backend API

| Concern | Implementation |
| --- | --- |
| **Auth** | bcrypt + JWT carrying user and active organization · role re-read from `memberships` on every request · removing a member revokes access immediately |
| **Authorization** | `require_role("member")` style dependencies · comment deletion limited to author or admin · viewers cannot be assigned bills · assignees must belong to the organization |
| **Multi-tenancy (RLS)** | API role `policytrack_app` is `NOBYPASSRLS` · a `DO` block applies the same `org_id = app_org_id()` policy to every workspace table · per-user tables (reminders, dashboards, preferences, notifications) also require `user_id = app_user_id()` · saved filters are visible when `shared` or owned · a watchlist from another organization returns **404**, as if it did not exist |
| **Two database roles** | The **worker** role has `BYPASSRLS` (it must find watchers in every organization) but is granted only the tables its jobs use · the **API** role cannot write the shared bill catalog at all |
| **Background jobs** | Celery tasks: `bill_status_changed`, `bill_assigned`, `bill_commented`, `send_due_reminders` (every 5 min), `weekly_summary` (Mondays) · `deliver_email` retries with **exponential backoff** · tasks are enqueued **after commit** · `CELERY_EAGER=true` runs them inline for tests |
| **Email** | Every message is written to `email_outbox` first, then sent via SMTP when configured · failures are recorded and retried · `FOR UPDATE SKIP LOCKED` prevents two workers sending the same reminder |
| **Status feed** | `app/feed.py` applies status updates from a CSV or `--demo`, records a history event, and enqueues notifications · unchanged statuses are ignored |
| **Exports** | CSV via the `csv` module · PDF via **ReportLab** with a status summary and zebra-striped table · every export is audited |
| **Audit** | Activity history is the audit log · API role has no `UPDATE`/`DELETE` grant on it |

### Main endpoints

| Method | Path | Who |
| --- | --- | --- |
| `GET` | `/api/bills`, `/api/bills/{id}`, `/api/bills/facets` | viewer+ |
| `GET/POST/DELETE` | `/api/filters` | viewer+ (own) |
| `GET` | `/api/watchlists`, `/api/watchlists/{id}`, `…/export.csv`, `…/export.pdf` | viewer+ |
| `POST` | `/api/watchlists`, `/api/watchlists/{id}/items` | member+ |
| `DELETE` | `/api/watchlists/{id}` | admin+ |
| `POST/PUT` | `/api/bills/{id}/comments`, `/note`, `/assignment` | member+ |
| `POST` | `/api/bills/{id}/reminders` | viewer+ (own) |
| `GET/PUT` | `/api/dashboard`, `GET /api/stats`, `/api/stats/kpis` | viewer+ |
| `GET/POST` | `/api/notifications`, `/api/notifications/read` | viewer+ (own) |
| `GET/PUT` | `/api/me/notification-preferences` | viewer+ (own) |
| `GET` | `/api/activity` | viewer+ |
| `GET` | `/api/admin/email-outbox`, `/api/team/audit` | admin+ |

---

## How it works

### 1. System overview

```mermaid
flowchart LR
    U[Advocacy team member] --> W[React app]
    W -->|JWT| A[FastAPI]
    A -->|"as policytrack_app<br/>RLS enforced"| P[(PostgreSQL)]
    A -->|enqueue| R[(Redis)]
    R --> C[Celery worker]
    B[Celery beat] -->|schedules| R
    C -->|"as policytrack_worker<br/>limited grants"| P
    C --> M[SMTP / email outbox]
    F[Status feed] -->|update + enqueue| P
    F --> R
```

### 2. What a user does

```mermaid
flowchart TD
    S[Sign in] --> D[Dashboard: KPIs, charts, assignments]
    D --> CU[Customize widgets]
    S --> B[Search bills with filters]
    B --> SF[Save filter, private or shared]
    B --> AW[Add selected bills to a watchlist]
    B --> BP[Bill page]
    BP --> CM[Comment]
    BP --> NT[Edit internal note]
    BP --> AS[Assign to teammate]
    BP --> RM[Set a reminder]
    S --> WL[Watchlists]
    WL --> EX[Export CSV / PDF]
    S --> N[Notification centre]
    S --> ST[Notification preferences]
```

### 3. Status change → notifications

```mermaid
sequenceDiagram
    participant F as Status feed
    participant DB as PostgreSQL
    participant Q as Redis
    participant W as Celery worker
    participant U as Members
    F->>DB: UPDATE bills SET status, INSERT bill_events
    F->>Q: bill_status_changed(bill, old, new) after commit
    Q->>W: task
    W->>DB: find members of every org watching the bill
    loop each member
        W->>DB: read preferences
        alt high-priority only and bill is not high
            W->>W: skip
        else
            W->>DB: INSERT notification (if in-app on)
            W->>DB: INSERT email_outbox (if email on)
            W->>Q: deliver_email(id)
        end
    end
    Q->>W: deliver_email
    W->>U: SMTP (retries with backoff on failure)
```

### 4. Bill status lifecycle

```mermaid
stateDiagram-v2
    [*] --> introduced
    introduced --> in_committee
    in_committee --> failed
    in_committee --> passed_chamber
    passed_chamber --> passed_legislature
    passed_legislature --> signed
    passed_legislature --> vetoed
    signed --> [*]
    vetoed --> [*]
    failed --> [*]
```

Every transition creates a `bill_events` row and a notification for watchers.

### 5. Assignment

```mermaid
sequenceDiagram
    participant M as Member
    participant API as FastAPI
    participant DB as PostgreSQL
    participant W as Worker
    participant A as Assignee
    M->>API: PUT /api/bills/42/assignment {assignee_id, due_date}
    API->>DB: check assignee is a non-viewer member (RLS)
    API->>DB: upsert assignment + audit_log, COMMIT
    API->>W: bill_assigned.delay(...)
    W->>DB: notification + email_outbox for assignee
    W->>A: email
    A->>API: GET /api/notifications
```

### 6. Email delivery

```mermaid
stateDiagram-v2
    [*] --> queued: row in email_outbox
    queued --> sent: SMTP accepted
    queued --> recorded: SMTP not configured
    queued --> failed_attempt: SMTP error
    failed_attempt --> queued: retry after 60s x 2^n (max 5)
    sent --> [*]
    recorded --> [*]
```

---

## Architecture

```mermaid
flowchart LR
    subgraph Browser
        P[Dashboard · Bills · BillDetail · Watchlists · Activity · Team · Settings]
        AU[AuthProvider]
        BE[Notification bell - polls every 30s]
    end
    subgraph API[FastAPI]
        R1[auth] --- R2[bills] --- R3[workspace] --- R4[insights] --- R5[team]
        PDF[services/reports.py]
    end
    subgraph Jobs[Celery]
        T1[bill_status_changed] --- T2[bill_assigned] --- T3[send_due_reminders] --- T4[weekly_summary] --- T5[deliver_email]
    end
    subgraph PG[PostgreSQL]
        C1[(shared catalog: bills · events · votes · legislators)]
        C2[(tenants: organizations · users · memberships · invitations)]
        C3[(workspace: watchlists · items · comments · notes · assignments · saved_filters)]
        C4[(per-user: reminders · dashboards · prefs · notifications)]
        C5[(email_outbox · audit_log)]
    end
    Browser -->|/api| API
    API --> PG
    API -->|enqueue| Jobs
    Jobs --> PG
```

```mermaid
erDiagram
    organizations ||--o{ memberships : has
    users ||--o{ memberships : has
    organizations ||--o{ watchlists : owns
    watchlists ||--o{ watchlist_items : contains
    bills ||--o{ watchlist_items : tracked_in
    bills ||--o{ bill_events : history
    bills ||--o{ comments : discussed_in
    bills ||--o{ notes : noted_in
    bills ||--o{ assignments : assigned_in
    users ||--o{ reminders : sets
    users ||--o{ notifications : receives
    users ||--o{ notification_prefs : configures
    organizations ||--o{ audit_log : records
```

---

## State management

| State | Where it lives | Why |
| --- | --- | --- |
| User, organization, role | `lib/auth.tsx` (React context) | Used by the layout and role-aware actions |
| Bill filters and page | The URL (`?state=CA&state=NY&status=signed`) | Shareable and restorable; saved filters store the same object |
| Dashboard widgets | PostgreSQL `dashboards` (one row per user per organization) | The layout follows the user across devices |
| Notifications | Server, polled every 30 s by the bell | Simple and reliable; a WebSocket could replace polling |
| Saved filters | PostgreSQL, private or shared | Teams reuse the same views |
| Form state (comments, notes, assignment) | Component state | Local to the bill page |

---

## Getting started

### Docker

```bash
cp .env.example .env          # optionally add SMTP settings for real email
docker compose up --build
```

Open http://localhost:8080. API docs: http://localhost:8000/docs

| Email (password `Password123!`) | Organization / role |
| --- | --- |
| owner@policytrack.dev | Clean Air Coalition – owner |
| admin@policytrack.dev | Clean Air Coalition – admin |
| member@policytrack.dev | Clean Air Coalition – member |
| viewer@policytrack.dev | Clean Air Coalition – viewer |
| other@policytrack.dev | Green Futures Network – owner (second tenant) |

Simulate the legislative feed to see notifications arrive:

```bash
docker compose exec api python -m app.feed --demo
```

### Local development

Requires Python 3.12+, Node 22+ and PostgreSQL 16 (Redis optional).

```bash
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
createdb policytrack
export ADMIN_DATABASE_URL=postgresql+psycopg://postgres:postgres@localhost:5432/policytrack
python -m app.migrate && python -m app.seed
CELERY_EAGER=true uvicorn app.main:app --reload      # no Redis needed

# or, with Redis running:
uvicorn app.main:app --reload
celery -A app.worker worker --loglevel=info
celery -A app.worker beat --loglevel=info

cd ../frontend && npm install && npm run dev
```

### Environment variables

| Variable | Purpose |
| --- | --- |
| `DATABASE_URL` | API connection (RLS enforced) |
| `WORKER_DATABASE_URL` | Background job connection (worker role) |
| `ADMIN_DATABASE_URL` | Owner connection for `migrate` and `seed` |
| `REDIS_URL` | Celery broker |
| `CELERY_EAGER` | `true` runs tasks inline (tests, single-process demo) |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `MAIL_FROM` | Optional real email delivery |
| `APP_URL` | Link base used in emails |
| `JWT_SECRET`, `CORS_ORIGINS` | Auth and CORS |

---

## Scripts

| Command | Description |
| --- | --- |
| `python -m app.migrate` | Create API and worker roles, apply schema, RLS and grants |
| `python -m app.seed` | Load the sample catalog and two demo organizations |
| `python -m app.feed --demo` | Advance a few bills and trigger notifications |
| `python -m app.feed updates.csv` | Apply status updates from a CSV |
| `celery -A app.worker worker` | Run background jobs |
| `celery -A app.worker beat` | Schedule reminders and weekly summaries |
| `pytest -q` | Run the 16 backend tests (tasks run eagerly) |
| `npm run dev` / `npm run build` / `npm run preview` | Web app |
| `npx playwright test` | End-to-end tests on desktop and mobile |
| `docker compose up --build` | Full stack including Redis, worker and beat |

---

## Testing

| Layer | Tool | What is covered |
| --- | --- | --- |
| API + jobs | **Pytest** against PostgreSQL with the real schema and RLS, Celery in eager mode | search filters · bill detail · **organizations cannot see each other's watchlists, exports or comments** · cannot add to another org's watchlist · cannot assign outside the org · viewer read-only · member vs admin deletion · watchlist → note → assignment → **notification and email** → activity · CSV/PDF exports · private vs shared filters · dashboard validation · **status change fan-out honouring preferences** · reminders sent once · weekly summary · database role flags · invitation flow |
| Browser | **Playwright** on Desktop Chrome and Pixel 7 | member search and watchlist · commenting · viewer read-only |
| CI | **GitHub Actions** | backend tests → frontend build → Playwright against the running stack |

---

## Project structure

```
policytrack/
├── backend/
│   ├── app/
│   │   ├── core/            # config, RLS-aware sessions, JWT + RBAC, audit
│   │   ├── routers/         # auth, bills, workspace, insights, team
│   │   ├── services/        # notifications.py (fan-out, reminders, summaries, email), reports.py (PDF)
│   │   ├── worker.py        # Celery app, tasks, beat schedule
│   │   ├── feed.py          # legislative status feed
│   │   └── main.py · migrate.py · seed.py
│   ├── db/schema.sql        # tables, RLS policies, invitation function
│   └── tests/
├── frontend/
│   ├── src/
│   │   ├── components/      # Layout (with notification bell), badges, UI primitives
│   │   ├── lib/             # api client, auth context, data hook
│   │   └── pages/           # Dashboard, Bills, BillDetail, Watchlists, Team, Settings, Login
│   └── e2e/
├── docs/screenshots/
├── .github/workflows/       # ci.yml, deploy.yml
└── docker-compose.yml       # db, redis, migrate, api, worker, beat, web
```

---

## Security

The API is built so that data access is enforced by the database as well as by the application code:

- **Row-Level Security.** `backend/db/schema.sql` enables PostgreSQL Row-Level Security, and the API connects as a non-owner role (`APP_DB_ROLE`) so the policies apply. Migrations and seeding use a separate owner connection.
- **Passwords** are hashed with **bcrypt**.
- **Tokens** are signed JWTs (HS256) that expire after `JWT_EXPIRE_MINUTES` (default 12 hours); invalid or expired tokens get a 401.
- **Role checks** are applied per route (`require_role`) on top of the row-level policies.
- **CORS** is an allow-list from `CORS_ORIGINS`, not a wildcard.
- **Headers:** the API sends `X-Content-Type-Options: nosniff` and `X-Frame-Options: DENY`; the web container's nginx also sends `Referrer-Policy: strict-origin-when-cross-origin`.
- **Audit log:** sensitive actions are recorded through `backend/app/core/audit.py`.
- **Secrets** come from the environment. The built-in default `JWT_SECRET` (`change-me-in-production`) is only for local use and **must be replaced**; the deploy workflow reads it from Google Secret Manager.
- **Not implemented:** login rate limiting or account lockout.

## Deployment

`docker-compose.yml` starts the whole stack: PostgreSQL 16, a one-shot `migrate` service (migrations and seed data), the API on port 8000 and the web app (nginx) on port 8080.


```bash
docker compose up --build
# Web → http://localhost:8080   API → http://localhost:8000/docs
```

**CI** (`.github/workflows/ci.yml`) runs the backend tests, builds the frontend and runs the Playwright end-to-end tests against the running stack.

**Cloud Run:** `.github/workflows/deploy.yml` builds the images and deploys the API and web app to Google Cloud Run. It is a manual workflow (`workflow_dispatch`) that needs these repository secrets: `GCP_PROJECT_ID`, `GCP_REGION`, `GCP_WORKLOAD_IDENTITY_PROVIDER`, `GCP_SERVICE_ACCOUNT`, and Secret Manager entries `policytrack-database-url` and `policytrack-jwt-secret`.

## Configuration

Settings are read from environment variables in `backend/app/core/config.py` (see `.env.example`).

| Variable | Default | Purpose |
| --- | --- | --- |
| `DATABASE_URL`, `ADMIN_DATABASE_URL` | local PostgreSQL | Runtime (non-owner) and migration (owner) connections |
| `APP_DB_ROLE` / `APP_DB_PASSWORD` | `policytrack_app` | Role the API connects as, so Row-Level Security applies |
| `WORKER_DB_ROLE` / `WORKER_DB_PASSWORD` | `policytrack_worker` | Role the background worker connects as |
| `JWT_SECRET` | `change-me-in-production` | Signing key for access tokens. **Must be replaced** |
| `JWT_EXPIRE_MINUTES` | `720` | Token lifetime (12 hours) |
| `CORS_ORIGINS` | `http://localhost:5173` | Comma-separated allowed origins |
| `REDIS_URL` | `redis://localhost:6379/0` | Celery broker |
| `CELERY_EAGER` | `false` | Run tasks inline (used in tests) |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `MAIL_FROM` | unset / `587` | Optional email delivery. Without SMTP, emails are recorded in the `email_outbox` table |
| `APP_URL` | `http://localhost:8080` | Base URL used in links |

## Extending the project

- **New API area:** add a router module under `backend/app/routers/` and include it in `backend/app/main.py`.
- **New table:** add it to `backend/db/schema.sql` together with its Row-Level Security policy, then cover it in `backend/tests/`.
- **New screen:** add a feature under `frontend/src/` and a Playwright test under `frontend/e2e/`.

## Future improvements

1. **WebSockets or Server-Sent Events** for instant notifications instead of polling.
2. **A real legislative data provider** behind `feed.py`, run on a schedule.
3. **@mentions** in comments with targeted notifications.
4. **Bill text diffs** between versions, with notes anchored to sections.
5. **Calendar integration** for hearings and reminders (iCal feed).
6. **SSO (SAML/OIDC)** for larger organizations.
7. **Rate limiting** and refresh tokens in HttpOnly cookies.
8. **Alembic migrations** and **OpenTelemetry** tracing across API and worker.

## Further documentation

- [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md): layers, data flow and how the pieces fit together
- [`CONTRIBUTING.md`](CONTRIBUTING.md): workflow, conventions and the pull request checklist
- [`CHANGELOG.md`](CHANGELOG.md)
