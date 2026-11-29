"""Shared bill catalog: search with filters, detail with org-specific context, saved filters."""
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.security import CurrentUser, get_current_user

router = APIRouter(prefix="/api", tags=["bills"])
STATUSES = ["introduced", "in_committee", "passed_chamber", "passed_legislature", "signed", "vetoed", "failed"]


class BillFilters(BaseModel):
    q: str | None = Field(None, max_length=200)
    state: list[str] = []
    category: list[str] = []
    status: list[str] = []
    sponsor: str | None = Field(None, max_length=100)
    introduced_after: date | None = None
    watched_only: bool = False


def search_bills(db: Session, f: BillFilters, limit: int = 50, offset: int = 0):
    where, params = ["1=1"], {"limit": limit, "offset": offset}
    if f.q:
        where.append("(b.search @@ websearch_to_tsquery('english', :q) OR b.number ILIKE :like)")
        params.update(q=f.q, like=f"%{f.q}%")
    for key in ("state", "category", "status"):
        values = getattr(f, key)
        if values:
            where.append(f"b.{key} = ANY(:{key})")
            params[key] = values
    if f.sponsor:
        where.append("""EXISTS (SELECT 1 FROM bill_sponsors bs JOIN legislators l ON l.id = bs.legislator_id
                                WHERE bs.bill_id = b.id AND l.name ILIKE :sponsor)""")
        params["sponsor"] = f"%{f.sponsor}%"
    if f.introduced_after:
        where.append("b.introduced_on >= :after")
        params["after"] = f.introduced_after
    if f.watched_only:
        where.append("EXISTS (SELECT 1 FROM watchlist_items wi WHERE wi.bill_id = b.id)")  # RLS scopes to this org
    rows = db.execute(text(f"""
        SELECT b.id, b.state, b.number, b.title, b.category, b.status, b.introduced_on, b.updated_at,
               (SELECT string_agg(l.name, ', ') FROM bill_sponsors bs JOIN legislators l ON l.id = bs.legislator_id
                 WHERE bs.bill_id = b.id) AS sponsors,
               EXISTS (SELECT 1 FROM watchlist_items wi WHERE wi.bill_id = b.id) AS watched,
               count(*) OVER () AS total
        FROM bills b WHERE {' AND '.join(where)}
        ORDER BY b.updated_at DESC, b.id LIMIT :limit OFFSET :offset"""), params).mappings().all()
    total = rows[0]["total"] if rows else 0
    return total, [{k: v for k, v in r.items() if k != "total"} for r in rows]


@router.get("/bills")
def list_bills(q: str | None = None, state: list[str] = Query([]), category: list[str] = Query([]),
               status: list[str] = Query([]), sponsor: str | None = None, introduced_after: date | None = None,
               watched_only: bool = False, limit: int = Query(25, ge=1, le=100), offset: int = Query(0, ge=0),
               db: Session = Depends(get_db), _: CurrentUser = Depends(get_current_user)):
    f = BillFilters(q=q, state=state, category=category, status=status, sponsor=sponsor,
                    introduced_after=introduced_after, watched_only=watched_only)
    total, results = search_bills(db, f, limit, offset)
    return {"total": total, "results": results}


@router.get("/bills/facets")
def facets(db: Session = Depends(get_db), _: CurrentUser = Depends(get_current_user)):
    return {"states": db.execute(text("SELECT DISTINCT state FROM bills ORDER BY 1")).scalars().all(),
            "categories": db.execute(text("SELECT DISTINCT category FROM bills ORDER BY 1")).scalars().all(),
            "statuses": STATUSES}


@router.get("/bills/{bill_id}")
def bill_detail(bill_id: int, db: Session = Depends(get_db), user: CurrentUser = Depends(get_current_user)):
    bill = db.execute(text("""SELECT id, state, number, title, summary, category, status, session_year, introduced_on, updated_at
                              FROM bills WHERE id = :id"""), {"id": bill_id}).mappings().first()
    if not bill:
        raise HTTPException(404, "Bill not found")
    q = lambda sql: [dict(r) for r in db.execute(text(sql), {"id": bill_id}).mappings()]  # noqa: E731
    # Everything below the catalog data is filtered to the caller's organization by RLS.
    assignment = db.execute(text("""SELECT a.assignee_id, u.full_name AS assignee, a.due_date FROM assignments a
                                    JOIN users u ON u.id = a.assignee_id WHERE a.bill_id = :id"""), {"id": bill_id}).mappings().first()
    note = db.execute(text("""SELECT n.body, n.updated_at, u.full_name AS updated_by FROM notes n
                              LEFT JOIN users u ON u.id = n.updated_by WHERE n.bill_id = :id"""), {"id": bill_id}).mappings().first()
    return {
        **dict(bill),
        "sponsors": q("""SELECT l.name, l.party, bs.is_primary FROM bill_sponsors bs JOIN legislators l ON l.id = bs.legislator_id
                         WHERE bs.bill_id = :id ORDER BY bs.is_primary DESC"""),
        "history": q("SELECT event_date, status, description FROM bill_events WHERE bill_id = :id ORDER BY event_date, id"),
        "votes": q("SELECT vote_date, chamber, yes, no, passed FROM bill_votes WHERE bill_id = :id ORDER BY vote_date"),
        "watchlists": q("""SELECT w.id, w.name, wi.priority, wi.position FROM watchlist_items wi
                           JOIN watchlists w ON w.id = wi.watchlist_id WHERE wi.bill_id = :id"""),
        "comments": q("""SELECT c.id, c.body, c.created_at, u.full_name AS author, c.user_id FROM comments c
                         JOIN users u ON u.id = c.user_id WHERE c.bill_id = :id ORDER BY c.created_at"""),
        "note": dict(note) if note else None,
        "assignment": dict(assignment) if assignment else None,
        "my_reminders": q("SELECT id, remind_at, note, sent_at FROM reminders WHERE bill_id = :id ORDER BY remind_at"),
        "can_edit": user.has_role("member"),
    }


# ------------------------------------------------------------------ saved filters
class FilterIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    filters: BillFilters
    shared: bool = False


@router.get("/filters")
def list_filters(db: Session = Depends(get_db), _: CurrentUser = Depends(get_current_user)):
    return [dict(r) for r in db.execute(text("""
        SELECT f.id, f.name, f.filters, f.shared, u.full_name AS owner, f.user_id FROM saved_filters f
        JOIN users u ON u.id = f.user_id ORDER BY f.created_at DESC""")).mappings()]


@router.post("/filters", status_code=201)
def save_filter(body: FilterIn, db: Session = Depends(get_db), user: CurrentUser = Depends(get_current_user)):
    fid = db.execute(text("""INSERT INTO saved_filters (org_id, user_id, name, filters, shared)
                             VALUES (:o, :u, :n, CAST(:f AS jsonb), :s) RETURNING id"""),
                     {"o": user.org_id, "u": user.id, "n": body.name, "f": body.filters.model_dump_json(), "s": body.shared}).scalar_one()
    return {"id": fid}


@router.delete("/filters/{fid}", status_code=204)
def delete_filter(fid: int, db: Session = Depends(get_db), user: CurrentUser = Depends(get_current_user)):
    if not db.execute(text("DELETE FROM saved_filters WHERE id = :id AND user_id = :u RETURNING id"), {"id": fid, "u": user.id}).first():
        raise HTTPException(404, "Filter not found or not yours")

