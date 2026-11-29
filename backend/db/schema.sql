-- PolicyTrack schema with PostgreSQL Row-Level Security.
-- Shared bill catalog (public) + organization workspaces isolated by RLS.
-- The API connects as a NOBYPASSRLS role; background jobs use a separate worker role.

CREATE OR REPLACE FUNCTION app_user_id() RETURNS int LANGUAGE sql STABLE AS
$$ SELECT NULLIF(current_setting('app.user_id', true), '')::int $$;
CREATE OR REPLACE FUNCTION app_org_id() RETURNS int LANGUAGE sql STABLE AS
$$ SELECT NULLIF(current_setting('app.org_id', true), '')::int $$;

-- ---------------------------------------------------------------- tenants
CREATE TABLE IF NOT EXISTS organizations (
    id          serial PRIMARY KEY,
    name        text NOT NULL,
    created_at  timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS users (
    id             serial PRIMARY KEY,
    email          text NOT NULL UNIQUE,
    password_hash  text NOT NULL,
    full_name      text NOT NULL,
    created_at     timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS memberships (
    org_id      int NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    user_id     int NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    role        text NOT NULL CHECK (role IN ('owner', 'admin', 'member', 'viewer')),
    created_at  timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (org_id, user_id)
);
CREATE TABLE IF NOT EXISTS invitations (
    id           serial PRIMARY KEY,
    org_id       int NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    email        text NOT NULL,
    role         text NOT NULL CHECK (role IN ('admin', 'member', 'viewer')),
    token        text NOT NULL UNIQUE,
    invited_by   int REFERENCES users(id),
    accepted_at  timestamptz,
    created_at   timestamptz NOT NULL DEFAULT now()
);

-- ---------------------------------------------------------------- shared bill catalog
CREATE TABLE IF NOT EXISTS legislators (
    id     serial PRIMARY KEY,
    name   text NOT NULL,
    party  text NOT NULL,
    state  char(2) NOT NULL
);
CREATE TABLE IF NOT EXISTS bills (
    id             serial PRIMARY KEY,
    state          char(2) NOT NULL,
    number         text NOT NULL,
    title          text NOT NULL,
    summary        text NOT NULL,
    category       text NOT NULL,
    status         text NOT NULL CHECK (status IN ('introduced', 'in_committee', 'passed_chamber',
                                                    'passed_legislature', 'signed', 'vetoed', 'failed')),
    session_year   int NOT NULL,
    introduced_on  date NOT NULL,
    updated_at     timestamptz NOT NULL DEFAULT now(),
    search         tsvector GENERATED ALWAYS AS (
                     to_tsvector('english', number || ' ' || title || ' ' || summary)) STORED,
    UNIQUE (state, session_year, number)
);
CREATE INDEX IF NOT EXISTS ix_bills_search ON bills USING gin (search);
CREATE TABLE IF NOT EXISTS bill_sponsors (
    bill_id        int NOT NULL REFERENCES bills(id) ON DELETE CASCADE,
    legislator_id  int NOT NULL REFERENCES legislators(id),
    is_primary     boolean NOT NULL DEFAULT false,
    PRIMARY KEY (bill_id, legislator_id)
);
CREATE TABLE IF NOT EXISTS bill_events (
    id          serial PRIMARY KEY,
    bill_id     int NOT NULL REFERENCES bills(id) ON DELETE CASCADE,
    event_date  date NOT NULL,
    status      text NOT NULL,
    description text NOT NULL,
    created_at  timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS bill_votes (
    id         serial PRIMARY KEY,
    bill_id    int NOT NULL REFERENCES bills(id) ON DELETE CASCADE,
    vote_date  date NOT NULL,
    chamber    text NOT NULL,
    yes        int NOT NULL,
    no         int NOT NULL,
    passed     boolean NOT NULL
);

-- ---------------------------------------------------------------- organization workspace
CREATE TABLE IF NOT EXISTS watchlists (
    id           serial PRIMARY KEY,
    org_id       int NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    name         text NOT NULL,
    description  text,
    created_by   int REFERENCES users(id),
    created_at   timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS watchlist_items (
    watchlist_id  int NOT NULL REFERENCES watchlists(id) ON DELETE CASCADE,
    bill_id       int NOT NULL REFERENCES bills(id) ON DELETE CASCADE,
    org_id        int NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    priority      text NOT NULL DEFAULT 'medium' CHECK (priority IN ('low', 'medium', 'high')),
    position      text CHECK (position IN ('support', 'oppose', 'monitor')),
    added_by      int REFERENCES users(id),
    added_at      timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (watchlist_id, bill_id)
);
CREATE TABLE IF NOT EXISTS comments (
    id          serial PRIMARY KEY,
    org_id      int NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    bill_id     int NOT NULL REFERENCES bills(id) ON DELETE CASCADE,
    user_id     int NOT NULL REFERENCES users(id),
    body        text NOT NULL CHECK (length(body) BETWEEN 1 AND 4000),
    created_at  timestamptz NOT NULL DEFAULT now()
);
-- Internal notes: one living note per bill per organization (e.g. talking points, strategy).
CREATE TABLE IF NOT EXISTS notes (
    org_id      int NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    bill_id     int NOT NULL REFERENCES bills(id) ON DELETE CASCADE,
    body        text NOT NULL,
    updated_by  int REFERENCES users(id),
    updated_at  timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (org_id, bill_id)
);
CREATE TABLE IF NOT EXISTS assignments (
    org_id       int NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    bill_id      int NOT NULL REFERENCES bills(id) ON DELETE CASCADE,
    assignee_id  int NOT NULL REFERENCES users(id),
    assigned_by  int REFERENCES users(id),
    due_date     date,
    created_at   timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (org_id, bill_id)
);
CREATE TABLE IF NOT EXISTS reminders (
    id          serial PRIMARY KEY,
    org_id      int NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    user_id     int NOT NULL REFERENCES users(id),
    bill_id     int NOT NULL REFERENCES bills(id) ON DELETE CASCADE,
    remind_at   timestamptz NOT NULL,
    note        text NOT NULL,
    sent_at     timestamptz
);
CREATE TABLE IF NOT EXISTS saved_filters (
    id          serial PRIMARY KEY,
    org_id      int NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    user_id     int NOT NULL REFERENCES users(id),
    name        text NOT NULL,
    filters     jsonb NOT NULL,
    shared      boolean NOT NULL DEFAULT false,
    created_at  timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS dashboards (
    org_id      int NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    user_id     int NOT NULL REFERENCES users(id),
    widgets     jsonb NOT NULL,
    updated_at  timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (org_id, user_id)
);
CREATE TABLE IF NOT EXISTS notification_prefs (
    org_id                int NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    user_id               int NOT NULL REFERENCES users(id),
    email_status_changes  boolean NOT NULL DEFAULT true,
    email_weekly_summary  boolean NOT NULL DEFAULT true,
    in_app                boolean NOT NULL DEFAULT true,
    only_high_priority    boolean NOT NULL DEFAULT false,
    PRIMARY KEY (org_id, user_id)
);
CREATE TABLE IF NOT EXISTS notifications (
    id          bigserial PRIMARY KEY,
    org_id      int NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    user_id     int NOT NULL REFERENCES users(id),
    kind        text NOT NULL CHECK (kind IN ('status_change', 'assignment', 'reminder', 'comment', 'weekly_summary')),
    bill_id     int REFERENCES bills(id) ON DELETE CASCADE,
    message     text NOT NULL,
    read_at     timestamptz,
    created_at  timestamptz NOT NULL DEFAULT now()
);
-- Every email the system sends is recorded here (and delivered via SMTP when configured).
CREATE TABLE IF NOT EXISTS email_outbox (
    id          bigserial PRIMARY KEY,
    org_id      int REFERENCES organizations(id) ON DELETE CASCADE,
    to_email    text NOT NULL,
    subject     text NOT NULL,
    body        text NOT NULL,
    kind        text NOT NULL,
    sent_at     timestamptz,
    error       text,
    created_at  timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS audit_log (
    id          bigserial PRIMARY KEY,
    org_id      int NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    user_id     int REFERENCES users(id),
    action      text NOT NULL,
    entity      text NOT NULL,
    entity_id   int,
    detail      jsonb NOT NULL DEFAULT '{}',
    created_at  timestamptz NOT NULL DEFAULT now()
);

-- ---------------------------------------------------------------- Row-Level Security
DO $$
DECLARE t text;
BEGIN
    -- Every organization-owned table gets the same isolation policy.
    FOREACH t IN ARRAY ARRAY['invitations', 'watchlists', 'watchlist_items', 'comments', 'notes', 'assignments',
                             'saved_filters', 'email_outbox']
    LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
        EXECUTE format('DROP POLICY IF EXISTS org_isolation ON %I', t);
        EXECUTE format('CREATE POLICY org_isolation ON %I USING (org_id = app_org_id()) WITH CHECK (org_id = app_org_id())', t);
    END LOOP;
    -- Per-user tables inside an organization.
    FOREACH t IN ARRAY ARRAY['reminders', 'dashboards', 'notification_prefs', 'notifications']
    LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
        EXECUTE format('DROP POLICY IF EXISTS user_isolation ON %I', t);
        EXECUTE format('CREATE POLICY user_isolation ON %I USING (org_id = app_org_id() AND user_id = app_user_id())
                        WITH CHECK (org_id = app_org_id() AND user_id = app_user_id())', t);
    END LOOP;
END $$;

-- Saved filters may be shared with the whole organization.
DROP POLICY IF EXISTS org_isolation ON saved_filters;
CREATE POLICY saved_filters_access ON saved_filters
    USING (org_id = app_org_id() AND (shared OR user_id = app_user_id()))
    WITH CHECK (org_id = app_org_id() AND user_id = app_user_id());

ALTER TABLE memberships ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS memberships_access ON memberships;
CREATE POLICY memberships_access ON memberships
    USING (org_id = app_org_id() OR user_id = app_user_id()) WITH CHECK (org_id = app_org_id());

ALTER TABLE audit_log ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS audit_read ON audit_log;
CREATE POLICY audit_read ON audit_log FOR SELECT USING (org_id = app_org_id());
DROP POLICY IF EXISTS audit_insert ON audit_log;
CREATE POLICY audit_insert ON audit_log FOR INSERT WITH CHECK (org_id = app_org_id());

CREATE OR REPLACE FUNCTION accept_invitation(p_token text, p_user_id int)
RETURNS TABLE (org_id int, role text)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public AS $$
#variable_conflict use_column
DECLARE inv invitations%ROWTYPE;
BEGIN
    SELECT * INTO inv FROM invitations i
     WHERE i.token = p_token AND i.accepted_at IS NULL AND i.created_at > now() - interval '7 days'
       AND lower(i.email) = (SELECT lower(u.email) FROM users u WHERE u.id = p_user_id);
    IF NOT FOUND THEN RAISE EXCEPTION 'invalid_invitation'; END IF;
    INSERT INTO memberships (org_id, user_id, role) VALUES (inv.org_id, p_user_id, inv.role)
        ON CONFLICT (org_id, user_id) DO NOTHING;
    UPDATE invitations SET accepted_at = now() WHERE id = inv.id;
    RETURN QUERY SELECT inv.org_id, inv.role;
END $$;
