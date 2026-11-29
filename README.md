# PolicyTrack – Climate Policy & Bill Monitoring Platform

PolicyTrack is a multi-tenant platform where advocacy organizations, lawmakers' offices and policy teams monitor climate-related bills, build custom watchlists, collaborate on strategy and get notified when legislation moves.

> **Data notice:** the bill catalog, legislators and votes are **fictional sample data** created by `backend/app/seed.py` (state codes are real). In production the catalog would be fed by a legislative data provider through `app/feed.py`.

## Features

**Bill tracking** – full-text search plus multi-select filters for state, category and status, sponsor search, and a "watched by us" filter. Bill pages show sponsors, status history and floor votes.

**Organization workspaces** – each organization has its own watchlists (with priority and support/oppose/monitor position per bill), members, invitations and roles. Organization data is isolated at the database level.

**Collaboration** – threaded team comments, a shared internal note per bill (talking points, strategy), bill assignment with due dates, personal reminders, and an activity history of everything the team does.

**Customizable dashboards** – each user picks, orders and configures widgets: KPIs, bar or pie charts of watched bills grouped by status, state or category (optionally scoped to one watchlist), assignments, recently updated bills and team activity. Saved filters can be kept private or shared with the team. Watchlists export to CSV and PDF.

**Notifications** – when a watched bill changes status, a Celery task notifies every member of every organization watching it, in-app and by email, according to each person's preferences (in-app on/off, status emails on/off, weekly summary on/off, high-priority only). Assignments and comments notify the assignee. Reminders and a Monday weekly summary run on Celery beat.

**Security** – JWT auth, organization-level RBAC enforced server-side on every endpoint, PostgreSQL Row-Level Security on every workspace table, an append-only audit log, and a read-only shared catalog for the API.

## Architecture

```
React + TypeScript (Vite, Tailwind, Recharts)
        │ JWT
        ▼
FastAPI ── RBAC (role re-read on every request) ──► PostgreSQL as policytrack_app (NOBYPASSRLS)
   │                                                 app.org_id / app.user_id set per transaction
   │ enqueue
   ▼
Redis ──► Celery worker + beat ──► PostgreSQL as policytrack_worker (BYPASSRLS, limited grants)
                                └─► SMTP (optional) / email_outbox
```

### Access control in detail

| Role | Can |
| --- | --- |
| viewer | read bills, watchlists, comments, notes, activity; manage own reminders and notification settings |
| member | + create watchlists, add/remove bills, comment, edit notes, assign bills |
| admin | + delete watchlists, invite and manage members below admin, see the email log and audit log |
| owner | + manage admins |

- **Database isolation:** [`backend/db/schema.sql`](backend/db/schema.sql) enables RLS on every organization table (`org_id = app_org_id()`), and on per-user tables such as reminders, dashboards, notification preferences and notifications (`org_id` *and* `user_id` must match). Another organization's watchlist returns 404, as if it did not exist.
- **Two database roles:** the API role cannot bypass RLS and cannot write the shared bill catalog. The worker role can read across organizations (it has to, to fan out notifications), but it is only granted the tables the jobs use.
- **Invitations** are accepted through a narrow `SECURITY DEFINER` function; tokens expire after 7 days and only work for the invited email.
- **Audit log:** every create, track, comment, note edit, assignment, export and role change is recorded, and the API role cannot update or delete entries.

## Run locally

### Docker

```bash
cp .env.example .env
docker compose up --build
```

This starts PostgreSQL, Redis, the API, a Celery worker, Celery beat and the web app. Open http://localhost:8080 (password `Password123!` for every demo account):

| Email | Organization / role |
| --- | --- |
| owner@policytrack.dev | Clean Air Coalition – owner |
| admin@policytrack.dev | Clean Air Coalition – admin |
| member@policytrack.dev | Clean Air Coalition – member |
| viewer@policytrack.dev | Clean Air Coalition – viewer |
| other@policytrack.dev | Green Futures Network – owner (a second tenant) |

To simulate the legislative feed and trigger notifications:

```bash
docker compose exec api python -m app.feed --demo
```

### Without Docker

Requires Python 3.12+, Node 22+, PostgreSQL 16 and (optionally) Redis.

```bash
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
createdb policytrack
export ADMIN_DATABASE_URL=postgresql+psycopg://postgres:postgres@localhost:5432/policytrack
python -m app.migrate && python -m app.seed

# Either run Redis + a worker ...
uvicorn app.main:app --reload
celery -A app.worker worker --loglevel=info
# ... or run tasks inline without Redis:
CELERY_EAGER=true uvicorn app.main:app --reload

cd ../frontend && npm install && npm run dev
```

## Tests

```bash
cd backend && pytest -q              # 16 tests against a real PostgreSQL (Celery runs eagerly)
cd frontend && npx playwright test   # end-to-end on desktop and mobile viewports
```

Backend tests cover search filters, cross-organization isolation (watchlists, exports, comments, item insertion, assignments), viewer read-only enforcement, role-gated deletion, the full watchlist → note → assignment → notification → activity flow, CSV/PDF exports, shared vs private filters, dashboard validation, status-change fan-out honouring preferences, reminders, weekly summaries, and the database role configuration.

## Feed format

`python -m app.feed updates.csv` with columns `state, session_year, number, status, description[, event_date]`. A row whose status differs from the current one updates the bill, records a history event and enqueues notifications. Unchanged rows are ignored.

## CI/CD

- `.github/workflows/ci.yml` – backend tests with a PostgreSQL service, frontend build, and Playwright tests against a running stack.
- `.github/workflows/deploy.yml` – manual deploy of the API container to Google Cloud Run (configure the secrets listed in the file). Run the worker as a second Cloud Run service or on GKE, with Memorystore for Redis.

## Structure

```
backend/app/core              config, RLS-aware sessions, JWT + RBAC, audit
backend/app/routers           auth, bills, workspace (watchlists, collaboration, exports), insights, team
backend/app/services          notifications (fan-out, reminders, summaries, email), PDF reports
backend/app/worker.py         Celery app, tasks and beat schedule
backend/app/feed.py           legislative status feed
backend/db/schema.sql         tables, RLS policies, invitation function
frontend/src/pages            Dashboard, Bills, BillDetail, Watchlists, Team, Settings
```
