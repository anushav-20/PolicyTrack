"""Notification fan-out, reminders, weekly summaries and email delivery.

These functions run in Celery workers (or inline when CELERY_EAGER=true). They connect as the
worker database role, which can read across organizations to find everyone who should be told
about a change. API requests never use this connection.
"""
import logging
import smtplib
from email.message import EmailMessage

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection

from app.core.config import settings

log = logging.getLogger("policytrack.notifications")
_engine = None


def engine():
    global _engine
    if _engine is None:
        _engine = create_engine(settings.worker_database_url, pool_pre_ping=True, future=True)
    return _engine


def _prefs(conn: Connection, org_id: int, user_id: int) -> dict:
    row = conn.execute(text("SELECT * FROM notification_prefs WHERE org_id = :o AND user_id = :u"),
                       {"o": org_id, "u": user_id}).mappings().first()
    return dict(row) if row else {"email_status_changes": True, "email_weekly_summary": True, "in_app": True,
                                  "only_high_priority": False}


def _notify(conn: Connection, *, org_id: int, user_id: int, kind: str, bill_id: int | None, message: str,
            email: str | None = None, subject: str | None = None, body: str | None = None) -> list[int]:
    """Create an in-app notification and/or queue an email. Returns queued email ids."""
    prefs = _prefs(conn, org_id, user_id)
    if prefs["in_app"]:
        conn.execute(text("""INSERT INTO notifications (org_id, user_id, kind, bill_id, message)
                             VALUES (:o, :u, :k, :b, :m)"""),
                     {"o": org_id, "u": user_id, "k": kind, "b": bill_id, "m": message})
    queued = []
    wants_email = {"status_change": prefs["email_status_changes"], "weekly_summary": prefs["email_weekly_summary"]}.get(kind, True)
    if email and wants_email:
        queued.append(conn.execute(
            text("""INSERT INTO email_outbox (org_id, to_email, subject, body, kind)
                    VALUES (:o, :t, :s, :b, :k) RETURNING id"""),
            {"o": org_id, "t": email, "s": subject or message, "b": body or message, "k": kind},
        ).scalar_one())
    return queued


def on_status_change(bill_id: int, old_status: str, new_status: str) -> list[int]:
    """Tell every member of every organization watching this bill. Returns queued email ids."""
    with engine().begin() as conn:
        bill = conn.execute(text("SELECT state, number, title FROM bills WHERE id = :b"), {"b": bill_id}).mappings().one()
        watchers = conn.execute(text("""
            SELECT DISTINCT m.org_id, m.user_id, u.email, u.full_name,
                   max(CASE wi.priority WHEN 'high' THEN 3 WHEN 'medium' THEN 2 ELSE 1 END)
                       OVER (PARTITION BY m.org_id) AS top_priority
            FROM watchlist_items wi JOIN memberships m ON m.org_id = wi.org_id JOIN users u ON u.id = m.user_id
            WHERE wi.bill_id = :b"""), {"b": bill_id}).mappings().all()
        label = f"{bill['state']} {bill['number']}"
        msg = f"{label} moved from {old_status.replace('_', ' ')} to {new_status.replace('_', ' ')}: {bill['title']}"
        queued = []
        for w in watchers:
            if _prefs(conn, w["org_id"], w["user_id"])["only_high_priority"] and w["top_priority"] < 3:
                continue
            queued += _notify(conn, org_id=w["org_id"], user_id=w["user_id"], kind="status_change", bill_id=bill_id,
                              message=msg, email=w["email"], subject=f"[PolicyTrack] {label} is now {new_status.replace('_', ' ')}",
                              body=f"Hi {w['full_name']},\n\n{msg}\n\nOpen: {settings.app_url}/bills/{bill_id}\n")
    return queued


def on_assignment(org_id: int, bill_id: int, assignee_id: int, assigned_by_name: str) -> list[int]:
    with engine().begin() as conn:
        bill = conn.execute(text("SELECT state, number, title FROM bills WHERE id = :b"), {"b": bill_id}).mappings().one()
        user = conn.execute(text("SELECT email, full_name FROM users WHERE id = :u"), {"u": assignee_id}).mappings().one()
        msg = f"{assigned_by_name} assigned you {bill['state']} {bill['number']}: {bill['title']}"
        return _notify(conn, org_id=org_id, user_id=assignee_id, kind="assignment", bill_id=bill_id, message=msg,
                       email=user["email"], subject="[PolicyTrack] New bill assignment",
                       body=f"Hi {user['full_name']},\n\n{msg}\n\n{settings.app_url}/bills/{bill_id}\n")


def on_comment(org_id: int, bill_id: int, author_id: int, author_name: str) -> None:
    """Let the bill's assignee know about new discussion (in-app only)."""
    with engine().begin() as conn:
        assignee = conn.execute(text("SELECT assignee_id FROM assignments WHERE org_id = :o AND bill_id = :b"),
                                {"o": org_id, "b": bill_id}).scalar()
        if assignee and assignee != author_id:
            bill = conn.execute(text("SELECT state, number FROM bills WHERE id = :b"), {"b": bill_id}).mappings().one()
            _notify(conn, org_id=org_id, user_id=assignee, kind="comment", bill_id=bill_id,
                    message=f"{author_name} commented on {bill['state']} {bill['number']}")


def send_due_reminders() -> int:
    with engine().begin() as conn:
        due = conn.execute(text("""
            SELECT r.id, r.org_id, r.user_id, r.bill_id, r.note, u.email, b.state, b.number
            FROM reminders r JOIN users u ON u.id = r.user_id JOIN bills b ON b.id = r.bill_id
            WHERE r.sent_at IS NULL AND r.remind_at <= now() FOR UPDATE OF r SKIP LOCKED""")).mappings().all()
        for r in due:
            msg = f"Reminder for {r['state']} {r['number']}: {r['note']}"
            _notify(conn, org_id=r["org_id"], user_id=r["user_id"], kind="reminder", bill_id=r["bill_id"],
                    message=msg, email=r["email"], subject="[PolicyTrack] Reminder")
            conn.execute(text("UPDATE reminders SET sent_at = now() WHERE id = :id"), {"id": r["id"]})
    return len(due)


def weekly_summary() -> int:
    """Per member: watched bills with activity in the last 7 days, plus open assignments."""
    sent = 0
    with engine().begin() as conn:
        members = conn.execute(text("""SELECT m.org_id, m.user_id, u.email, u.full_name, o.name AS org
                                       FROM memberships m JOIN users u ON u.id = m.user_id
                                       JOIN organizations o ON o.id = m.org_id""")).mappings().all()
        for m in members:
            if not _prefs(conn, m["org_id"], m["user_id"])["email_weekly_summary"]:
                continue
            changes = conn.execute(text("""
                SELECT DISTINCT b.state, b.number, b.title, e.status, e.event_date
                FROM watchlist_items wi JOIN bills b ON b.id = wi.bill_id JOIN bill_events e ON e.bill_id = b.id
                WHERE wi.org_id = :o AND e.created_at > now() - interval '7 days'
                ORDER BY e.event_date DESC"""), {"o": m["org_id"]}).mappings().all()
            assigned = conn.execute(text("""SELECT b.state, b.number, b.title, a.due_date FROM assignments a
                                            JOIN bills b ON b.id = a.bill_id
                                            WHERE a.org_id = :o AND a.assignee_id = :u"""),
                                    {"o": m["org_id"], "u": m["user_id"]}).mappings().all()
            if not changes and not assigned:
                continue
            lines = [f"Weekly summary for {m['org']}", "", f"{len(changes)} update(s) on watched bills:"]
            lines += [f"  - {c['state']} {c['number']} {c['title']}: {c['status'].replace('_', ' ')} ({c['event_date']})" for c in changes]
            lines += ["", f"{len(assigned)} bill(s) assigned to you:"]
            lines += [f"  - {a['state']} {a['number']} {a['title']}" + (f" (due {a['due_date']})" if a["due_date"] else "") for a in assigned]
            _notify(conn, org_id=m["org_id"], user_id=m["user_id"], kind="weekly_summary", bill_id=None,
                    message=f"Weekly summary: {len(changes)} updates, {len(assigned)} assignments",
                    email=m["email"], subject=f"[PolicyTrack] Your weekly summary – {m['org']}", body="\n".join(lines))
            sent += 1
    return sent


def deliver_email(outbox_id: int) -> str:
    """Send one queued email through SMTP. Without SMTP settings the message stays in the outbox."""
    with engine().begin() as conn:
        mail = conn.execute(text("SELECT * FROM email_outbox WHERE id = :id AND sent_at IS NULL FOR UPDATE"),
                            {"id": outbox_id}).mappings().first()
        if not mail:
            return "skipped"
        if not settings.smtp_host:
            conn.execute(text("UPDATE email_outbox SET error = 'SMTP not configured; recorded only' WHERE id = :id"),
                         {"id": outbox_id})
            log.info("Email to %s recorded (SMTP not configured): %s", mail["to_email"], mail["subject"])
            return "recorded"
        msg = EmailMessage()
        msg["From"], msg["To"], msg["Subject"] = settings.mail_from, mail["to_email"], mail["subject"]
        msg.set_content(mail["body"])
        try:
            with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15) as smtp:
                smtp.starttls()
                if settings.smtp_user:
                    smtp.login(settings.smtp_user, settings.smtp_password)
                smtp.send_message(msg)
        except (smtplib.SMTPException, OSError) as exc:
            conn.execute(text("UPDATE email_outbox SET error = :e WHERE id = :id"), {"e": str(exc)[:500], "id": outbox_id})
            raise
        conn.execute(text("UPDATE email_outbox SET sent_at = now(), error = NULL WHERE id = :id"), {"id": outbox_id})
        return "sent"
