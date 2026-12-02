# Architecture

This document collects the architecture sections of the [README](../README.md) in one place for someone about to change PolicyTrack.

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
