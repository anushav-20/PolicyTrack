"""Create the API database role, apply db/schema.sql and grant least-privilege access.

Usage:  python -m app.migrate
"""
import re
from pathlib import Path

from sqlalchemy import create_engine, text

from app.core.config import settings

SCHEMA = Path(__file__).resolve().parent.parent / "db" / "schema.sql"


def _ensure_role(conn, role: str, password: str, bypass_rls: bool) -> None:
    if not re.fullmatch(r"[a-z_][a-z0-9_]*", role):
        raise ValueError(f"Role name {role!r} must be a simple lowercase identifier")
    if conn.execute(text("SELECT 1 FROM pg_roles WHERE rolname = :r"), {"r": role}).first():
        return
    # format() quotes the identifier and password safely on the server side.
    stmt = conn.execute(
        text("SELECT format('CREATE ROLE %I LOGIN ' || :rls || ' PASSWORD %L', CAST(:r AS text), CAST(:pw AS text))"),
        {"r": role, "pw": password, "rls": "BYPASSRLS" if bypass_rls else "NOBYPASSRLS"},
    ).scalar_one()
    conn.exec_driver_sql(stmt)


def migrate(admin_url: str | None = None) -> None:
    role, worker = settings.app_db_role, settings.worker_db_role
    engine = create_engine(admin_url or settings.admin_database_url, future=True)
    with engine.begin() as conn:
        # API role: subject to Row-Level Security.
        _ensure_role(conn, role, settings.app_db_password, bypass_rls=False)
        # Worker role: fans notifications out across organizations, so it bypasses RLS,
        # but it is only granted the tables the background jobs need.
        _ensure_role(conn, worker, settings.worker_db_password, bypass_rls=True)
        # Run through the raw driver so '%' in PL/pgSQL is not treated as a bind placeholder.
        conn.connection.dbapi_connection.execute(SCHEMA.read_text())
        conn.exec_driver_sql(f"GRANT USAGE ON SCHEMA public TO {role}")
        conn.exec_driver_sql(f"GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {role}")
        # The audit log is append-only for the API.
        conn.exec_driver_sql(f"REVOKE UPDATE, DELETE ON audit_log FROM {role}")
        # The shared bill catalog is read-only for the API; only the data feed (worker) updates it.
        conn.exec_driver_sql(f"REVOKE INSERT, UPDATE, DELETE ON bills, bill_events, bill_votes, legislators, "
                             f"bill_sponsors FROM {role}")
        conn.exec_driver_sql(f"GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {role}")
        conn.exec_driver_sql(f"GRANT EXECUTE ON FUNCTION accept_invitation(text, int) TO {role}")
        conn.exec_driver_sql(f"GRANT USAGE ON SCHEMA public TO {worker}")
        conn.exec_driver_sql(
            f"GRANT SELECT ON users, organizations, memberships, watchlists, watchlist_items, assignments, "
            f"notification_prefs, legislators, bill_sponsors TO {worker}")
        conn.exec_driver_sql(f"GRANT SELECT, INSERT, UPDATE ON bills, bill_events, bill_votes, reminders, "
                             f"notifications, email_outbox TO {worker}")
        conn.exec_driver_sql(f"GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {worker}")
    engine.dispose()


if __name__ == "__main__":
    migrate()
    print("Migration complete.")
