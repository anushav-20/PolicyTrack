"""Watchlists, collaboration (comments, notes, assignments, reminders), exports and activity."""
import csv
import io
from datetime import date, datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.audit import audit
from app.core.db import get_db
from app.core.security import CurrentUser, get_current_user, require_role
from app.services.reports import watchlist_pdf
from app.worker import bill_assigned, bill_commented

router = APIRouter(prefix="/api", tags=["workspace"])


def _bill_exists(db: Session, bill_id: int) -> None:
    if not db.execute(text("SELECT 1 FROM bills WHERE id = :b"), {"b": bill_id}).first():
        raise HTTPException(404, "Bill not found")


# ------------------------------------------------------------------ watchlists
class WatchlistIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    description: str | None = Field(None, max_length=500)


class ItemIn(BaseModel):
    bill_id: int
    priority: Literal["low", "medium", "high"] = "medium"
    position: Literal["support", "oppose", "monitor"] | None = None


@router.get("/watchlists")
def watchlists(db: Session = Depends(get_db), _: CurrentUser = Depends(get_current_user)):
    return [dict(r) for r in db.execute(text("""
        SELECT w.id, w.name, w.description, w.created_at, count(wi.bill_id) AS bills,
               count(*) FILTER (WHERE wi.priority = 'high') AS high_priority
        FROM watchlists w LEFT JOIN watchlist_items wi ON wi.watchlist_id = w.id
        GROUP BY w.id ORDER BY w.created_at""")).mappings()]


@router.post("/watchlists", status_code=201)
def create_watchlist(body: WatchlistIn, db: Session = Depends(get_db), user: CurrentUser = Depends(require_role("member"))):
    wid = db.execute(text("""INSERT INTO watchlists (org_id, name, description, created_by)
                             VALUES (:o, :n, :d, :u) RETURNING id"""),
                     {"o": user.org_id, "n": body.name, "d": body.description, "u": user.id}).scalar_one()
    audit(db, org_id=user.org_id, user_id=user.id, action="create", entity="watchlist", entity_id=wid)
    return {"id": wid}


def _watchlist(db: Session, wid: int) -> dict:
    wl = db.execute(text("SELECT id, name, description FROM watchlists WHERE id = :id"), {"id": wid}).mappings().first()
    if not wl:
        raise HTTPException(404, "Watchlist not found")  # also what another organization sees
    return dict(wl)


def _items(db: Session, wid: int) -> list[dict]:
    return [dict(r) for r in db.execute(text("""
        SELECT b.id, b.state, b.number, b.title, b.category, b.status, b.updated_at, wi.priority, wi.position,
               u.full_name AS assignee
        FROM watchlist_items wi JOIN bills b ON b.id = wi.bill_id
        LEFT JOIN assignments a ON a.bill_id = b.id LEFT JOIN users u ON u.id = a.assignee_id
        WHERE wi.watchlist_id = :w
        ORDER BY CASE wi.priority WHEN 'high' THEN 0 WHEN 'medium' THEN 1 ELSE 2 END, b.updated_at DESC"""), {"w": wid}).mappings()]


@router.get("/watchlists/{wid}")
def watchlist(wid: int, db: Session = Depends(get_db), _: CurrentUser = Depends(get_current_user)):
    return {**_watchlist(db, wid), "items": _items(db, wid)}


@router.delete("/watchlists/{wid}", status_code=204)
def delete_watchlist(wid: int, db: Session = Depends(get_db), user: CurrentUser = Depends(require_role("admin"))):
    _watchlist(db, wid)
    db.execute(text("DELETE FROM watchlists WHERE id = :id"), {"id": wid})
    audit(db, org_id=user.org_id, user_id=user.id, action="delete", entity="watchlist", entity_id=wid)


@router.post("/watchlists/{wid}/items", status_code=201)
def add_item(wid: int, body: ItemIn, db: Session = Depends(get_db), user: CurrentUser = Depends(require_role("member"))):
    _watchlist(db, wid)
    _bill_exists(db, body.bill_id)
    db.execute(text("""INSERT INTO watchlist_items (watchlist_id, bill_id, org_id, priority, position, added_by)
                       VALUES (:w, :b, :o, :p, :pos, :u)
                       ON CONFLICT (watchlist_id, bill_id) DO UPDATE SET priority = EXCLUDED.priority, position = EXCLUDED.position"""),
               {"w": wid, "b": body.bill_id, "o": user.org_id, "p": body.priority, "pos": body.position, "u": user.id})
    audit(db, org_id=user.org_id, user_id=user.id, action="track", entity="bill", entity_id=body.bill_id, detail={"watchlist": wid})
    return {"ok": True}


@router.delete("/watchlists/{wid}/items/{bill_id}", status_code=204)
def remove_item(wid: int, bill_id: int, db: Session = Depends(get_db), user: CurrentUser = Depends(require_role("member"))):
    db.execute(text("DELETE FROM watchlist_items WHERE watchlist_id = :w AND bill_id = :b"), {"w": wid, "b": bill_id})
    audit(db, org_id=user.org_id, user_id=user.id, action="untrack", entity="bill", entity_id=bill_id, detail={"watchlist": wid})


@router.get("/watchlists/{wid}/export.csv")
def export_csv(wid: int, db: Session = Depends(get_db), user: CurrentUser = Depends(get_current_user)):
    wl = _watchlist(db, wid)
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=["state", "number", "title", "category", "status", "priority", "position", "assignee"],
                       extrasaction="ignore")
    w.writeheader()
    w.writerows(_items(db, wid))
    audit(db, org_id=user.org_id, user_id=user.id, action="export_csv", entity="watchlist", entity_id=wid)
    return Response(buf.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="{wl["name"][:40]}.csv"'})


@router.get("/watchlists/{wid}/export.pdf")
def export_pdf(wid: int, db: Session = Depends(get_db), user: CurrentUser = Depends(get_current_user)):
    wl = _watchlist(db, wid)
    pdf = watchlist_pdf(user.org_name, wl["name"], wl["description"], _items(db, wid))
    audit(db, org_id=user.org_id, user_id=user.id, action="export_pdf", entity="watchlist", entity_id=wid)
    return Response(pdf, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{wl["name"][:40]}.pdf"'})


# ------------------------------------------------------------------ collaboration
class CommentIn(BaseModel):
    body: str = Field(min_length=1, max_length=4000)


@router.post("/bills/{bill_id}/comments", status_code=201)
def add_comment(bill_id: int, body: CommentIn, db: Session = Depends(get_db), user: CurrentUser = Depends(require_role("member"))):
    _bill_exists(db, bill_id)
    cid = db.execute(text("INSERT INTO comments (org_id, bill_id, user_id, body) VALUES (:o, :b, :u, :t) RETURNING id"),
                     {"o": user.org_id, "b": bill_id, "u": user.id, "t": body.body}).scalar_one()
    audit(db, org_id=user.org_id, user_id=user.id, action="comment", entity="bill", entity_id=bill_id)
    db.commit()
    bill_commented.delay(user.org_id, bill_id, user.id, user.full_name)
    return {"id": cid}


@router.delete("/comments/{cid}", status_code=204)
def delete_comment(cid: int, db: Session = Depends(get_db), user: CurrentUser = Depends(require_role("member"))):
    author = db.execute(text("SELECT user_id FROM comments WHERE id = :id"), {"id": cid}).scalar()
    if author is None:
        raise HTTPException(404, "Comment not found")
    if author != user.id and not user.has_role("admin"):
        raise HTTPException(403, "Only the author or an admin can delete a comment")
    db.execute(text("DELETE FROM comments WHERE id = :id"), {"id": cid})
    audit(db, org_id=user.org_id, user_id=user.id, action="delete", entity="comment", entity_id=cid)


class NoteIn(BaseModel):
    body: str = Field(max_length=20000)


@router.put("/bills/{bill_id}/note")
def save_note(bill_id: int, body: NoteIn, db: Session = Depends(get_db), user: CurrentUser = Depends(require_role("member"))):
    _bill_exists(db, bill_id)
    db.execute(text("""INSERT INTO notes (org_id, bill_id, body, updated_by) VALUES (:o, :b, :t, :u)
                       ON CONFLICT (org_id, bill_id) DO UPDATE SET body = EXCLUDED.body, updated_by = EXCLUDED.updated_by,
                       updated_at = now()"""), {"o": user.org_id, "b": bill_id, "t": body.body, "u": user.id})
    audit(db, org_id=user.org_id, user_id=user.id, action="edit_note", entity="bill", entity_id=bill_id)
    return {"ok": True}


class AssignIn(BaseModel):
    assignee_id: int
    due_date: date | None = None


@router.put("/bills/{bill_id}/assignment")
def assign(bill_id: int, body: AssignIn, db: Session = Depends(get_db), user: CurrentUser = Depends(require_role("member"))):
    _bill_exists(db, bill_id)
    role = db.execute(text("SELECT role FROM memberships WHERE org_id = app_org_id() AND user_id = :u"), {"u": body.assignee_id}).scalar()
    if role is None:
        raise HTTPException(422, "Assignee must be a member of your organization")
    if role == "viewer":
        raise HTTPException(422, "Viewers cannot be assigned bills")
    db.execute(text("""INSERT INTO assignments (org_id, bill_id, assignee_id, assigned_by, due_date) VALUES (:o, :b, :a, :u, :d)
                       ON CONFLICT (org_id, bill_id) DO UPDATE SET assignee_id = EXCLUDED.assignee_id,
                       assigned_by = EXCLUDED.assigned_by, due_date = EXCLUDED.due_date, created_at = now()"""),
               {"o": user.org_id, "b": bill_id, "a": body.assignee_id, "u": user.id, "d": body.due_date})
    audit(db, org_id=user.org_id, user_id=user.id, action="assign", entity="bill", entity_id=bill_id,
          detail={"assignee_id": body.assignee_id})
    db.commit()
    if body.assignee_id != user.id:
        bill_assigned.delay(user.org_id, bill_id, body.assignee_id, user.full_name)
    return {"ok": True}


@router.delete("/bills/{bill_id}/assignment", status_code=204)
def unassign(bill_id: int, db: Session = Depends(get_db), user: CurrentUser = Depends(require_role("member"))):
    db.execute(text("DELETE FROM assignments WHERE bill_id = :b"), {"b": bill_id})
    audit(db, org_id=user.org_id, user_id=user.id, action="unassign", entity="bill", entity_id=bill_id)


class ReminderIn(BaseModel):
    remind_at: datetime
    note: str = Field(min_length=1, max_length=300)


@router.post("/bills/{bill_id}/reminders", status_code=201)
def add_reminder(bill_id: int, body: ReminderIn, db: Session = Depends(get_db), user: CurrentUser = Depends(get_current_user)):
    _bill_exists(db, bill_id)
    when = body.remind_at if body.remind_at.tzinfo else body.remind_at.replace(tzinfo=timezone.utc)
    rid = db.execute(text("""INSERT INTO reminders (org_id, user_id, bill_id, remind_at, note)
                             VALUES (:o, :u, :b, :r, :n) RETURNING id"""),
                     {"o": user.org_id, "u": user.id, "b": bill_id, "r": when, "n": body.note}).scalar_one()
    return {"id": rid}


@router.delete("/reminders/{rid}", status_code=204)
def delete_reminder(rid: int, db: Session = Depends(get_db), _: CurrentUser = Depends(get_current_user)):
    db.execute(text("DELETE FROM reminders WHERE id = :id"), {"id": rid})


@router.get("/me/assignments")
def my_assignments(db: Session = Depends(get_db), user: CurrentUser = Depends(get_current_user)):
    return [dict(r) for r in db.execute(text("""
        SELECT b.id, b.state, b.number, b.title, b.status, a.due_date FROM assignments a JOIN bills b ON b.id = a.bill_id
        WHERE a.assignee_id = :u ORDER BY a.due_date NULLS LAST"""), {"u": user.id}).mappings()]


@router.get("/activity")
def activity(limit: int = 50, db: Session = Depends(get_db), _: CurrentUser = Depends(get_current_user)):
    """Organization activity history (audit log), visible to all members."""
    return [dict(r) for r in db.execute(text("""
        SELECT a.id, a.action, a.entity, a.entity_id, a.detail, a.created_at, u.full_name AS actor,
               CASE WHEN a.entity = 'bill' THEN (SELECT state || ' ' || number FROM bills WHERE id = a.entity_id) END AS bill
        FROM audit_log a LEFT JOIN users u ON u.id = a.user_id
        WHERE a.action <> 'login' ORDER BY a.created_at DESC LIMIT :l"""), {"l": min(max(limit, 1), 200)}).mappings()]

