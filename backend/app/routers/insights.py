"""Customizable dashboards, chart data, notifications and notification preferences."""
import json
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.security import CurrentUser, get_current_user

router = APIRouter(prefix="/api", tags=["insights"])

WIDGETS = Literal["kpis", "by_status", "by_state", "by_category", "my_assignments", "recent_activity",
                  "upcoming_reminders", "recently_updated"]
DEFAULT_WIDGETS = [{"type": "kpis"}, {"type": "by_status", "chart": "bar"}, {"type": "my_assignments"},
                   {"type": "recently_updated"}, {"type": "by_category", "chart": "pie"}, {"type": "recent_activity"}]


class Widget(BaseModel):
    type: WIDGETS
    chart: Literal["bar", "pie"] | None = None
    watchlist_id: int | None = None
    title: str | None = Field(None, max_length=60)


class DashboardIn(BaseModel):
    widgets: list[Widget] = Field(max_length=12)


@router.get("/dashboard")
def get_dashboard(db: Session = Depends(get_db), _: CurrentUser = Depends(get_current_user)):
    row = db.execute(text("SELECT widgets FROM dashboards")).scalar()  # RLS: only my row in this org
    return {"widgets": row or DEFAULT_WIDGETS}


@router.put("/dashboard")
def save_dashboard(body: DashboardIn, db: Session = Depends(get_db), user: CurrentUser = Depends(get_current_user)):
    db.execute(text("""INSERT INTO dashboards (org_id, user_id, widgets) VALUES (:o, :u, CAST(:w AS jsonb))
                       ON CONFLICT (org_id, user_id) DO UPDATE SET widgets = EXCLUDED.widgets, updated_at = now()"""),
               {"o": user.org_id, "u": user.id, "w": json.dumps([w.model_dump(exclude_none=True) for w in body.widgets])})
    return {"ok": True}


@router.get("/stats")
def stats(group_by: Literal["status", "state", "category", "priority", "position"] = "status",
          watchlist_id: int | None = None, db: Session = Depends(get_db), _: CurrentUser = Depends(get_current_user)):
    """Counts of the organization's watched bills grouped by a dimension (for custom charts)."""
    col = {"status": "b.status", "state": "b.state", "category": "b.category",
           "priority": "wi.priority", "position": "coalesce(wi.position, 'none')"}[group_by]
    rows = db.execute(text(f"""
        SELECT {col} AS key, count(DISTINCT b.id) AS count
        FROM watchlist_items wi JOIN bills b ON b.id = wi.bill_id
        WHERE CAST(:w AS int) IS NULL OR wi.watchlist_id = :w
        GROUP BY 1 ORDER BY 2 DESC"""), {"w": watchlist_id})
    return [dict(r) for r in rows.mappings()]


@router.get("/stats/kpis")
def kpis(db: Session = Depends(get_db), user: CurrentUser = Depends(get_current_user)):
    return db.execute(text("""
        SELECT (SELECT count(DISTINCT bill_id) FROM watchlist_items) AS tracked_bills,
               (SELECT count(*) FROM watchlists) AS watchlists,
               (SELECT count(DISTINCT wi.bill_id) FROM watchlist_items wi JOIN bills b ON b.id = wi.bill_id
                 WHERE b.status = 'signed') AS enacted,
               (SELECT count(*) FROM assignments WHERE assignee_id = :u) AS my_assignments,
               (SELECT count(*) FROM notifications WHERE read_at IS NULL) AS unread""" ), {"u": user.id}).mappings().one()


@router.get("/stats/recently-updated")
def recently_updated(db: Session = Depends(get_db), _: CurrentUser = Depends(get_current_user)):
    return [dict(r) for r in db.execute(text("""
        SELECT b.id, b.state, b.number, b.title, b.status, b.updated_at FROM bills b
        WHERE EXISTS (SELECT 1 FROM watchlist_items wi WHERE wi.bill_id = b.id)
        ORDER BY b.updated_at DESC, b.id LIMIT 8""")).mappings()]


# ------------------------------------------------------------------ notifications
@router.get("/notifications")
def notifications(unread_only: bool = False, db: Session = Depends(get_db), _: CurrentUser = Depends(get_current_user)):
    return [dict(r) for r in db.execute(text("""
        SELECT id, kind, bill_id, message, read_at, created_at FROM notifications
        WHERE NOT :u OR read_at IS NULL ORDER BY created_at DESC LIMIT 50"""), {"u": unread_only}).mappings()]


@router.post("/notifications/read")
def mark_read(ids: list[int] | None = None, db: Session = Depends(get_db), _: CurrentUser = Depends(get_current_user)):
    if ids:
        db.execute(text("UPDATE notifications SET read_at = now() WHERE id = ANY(:ids) AND read_at IS NULL"), {"ids": ids})
    else:
        db.execute(text("UPDATE notifications SET read_at = now() WHERE read_at IS NULL"))
    return {"ok": True}


class PrefsIn(BaseModel):
    email_status_changes: bool
    email_weekly_summary: bool
    in_app: bool
    only_high_priority: bool


@router.get("/me/notification-preferences")
def get_prefs(db: Session = Depends(get_db), _: CurrentUser = Depends(get_current_user)):
    row = db.execute(text("""SELECT email_status_changes, email_weekly_summary, in_app, only_high_priority
                             FROM notification_prefs""")).mappings().first()
    return dict(row) if row else PrefsIn(email_status_changes=True, email_weekly_summary=True, in_app=True,
                                         only_high_priority=False).model_dump()


@router.put("/me/notification-preferences")
def set_prefs(body: PrefsIn, db: Session = Depends(get_db), user: CurrentUser = Depends(get_current_user)):
    db.execute(text("""INSERT INTO notification_prefs (org_id, user_id, email_status_changes, email_weekly_summary, in_app,
                                                       only_high_priority)
                       VALUES (:o, :u, :a, :b, :c, :d)
                       ON CONFLICT (org_id, user_id) DO UPDATE SET email_status_changes = EXCLUDED.email_status_changes,
                         email_weekly_summary = EXCLUDED.email_weekly_summary, in_app = EXCLUDED.in_app,
                         only_high_priority = EXCLUDED.only_high_priority"""),
               {"o": user.org_id, "u": user.id, "a": body.email_status_changes, "b": body.email_weekly_summary,
                "c": body.in_app, "d": body.only_high_priority})
    return body


@router.get("/admin/email-outbox")
def outbox(db: Session = Depends(get_db), user: CurrentUser = Depends(get_current_user)):
    """Recent emails sent to this organization's members (admins only)."""
    if not user.has_role("admin"):
        raise HTTPException(403, "Requires admin role or higher")
    return [dict(r) for r in db.execute(text("""SELECT id, to_email, subject, kind, sent_at, error, created_at
                                                FROM email_outbox ORDER BY created_at DESC LIMIT 50""")).mappings()]
