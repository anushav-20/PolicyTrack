from datetime import datetime, timedelta, timezone

from app import feed
from app.services import notifications
from tests.conftest import admin_sql, login


def first_watchlist(client, headers):
    return client.get("/api/watchlists", headers=headers).json()[0]


# ------------------------------------------------------------------ auth + catalog
def test_health_and_auth(client):
    assert client.get("/api/health").json() == {"status": "ok"}
    assert client.get("/api/bills").status_code == 401


def test_search_filters(client, member):
    all_bills = client.get("/api/bills", params={"limit": 100}, headers=member).json()
    ca = client.get("/api/bills", params={"state": ["CA"], "limit": 100}, headers=member).json()
    assert 0 < ca["total"] < all_bills["total"] and all(b["state"] == "CA" for b in ca["results"])
    multi = client.get("/api/bills", params={"state": ["CA", "NY"], "status": ["signed"]}, headers=member).json()
    assert all(b["state"] in ("CA", "NY") and b["status"] == "signed" for b in multi["results"])
    wind = client.get("/api/bills", params={"q": "wind"}, headers=member).json()
    assert all("Wind" in b["title"] for b in wind["results"])
    watched = client.get("/api/bills", params={"watched_only": True, "limit": 100}, headers=member).json()
    assert watched["total"] > 0 and all(b["watched"] for b in watched["results"])


def test_bill_detail_has_history_and_votes(client, member):
    signed = client.get("/api/bills", params={"status": ["signed"]}, headers=member).json()["results"][0]
    bill = client.get(f"/api/bills/{signed['id']}", headers=member).json()
    assert bill["history"][-1]["status"] == "signed" and len(bill["votes"]) == 2 and bill["sponsors"]


# ------------------------------------------------------------------ multi-tenant isolation
def test_organizations_cannot_see_each_others_workspace(client, member, other_org):
    mine = first_watchlist(client, member)
    theirs = first_watchlist(client, other_org)
    assert mine["id"] != theirs["id"]
    assert client.get(f"/api/watchlists/{theirs['id']}", headers=member).status_code == 404
    assert client.get(f"/api/watchlists/{mine['id']}/export.csv", headers=other_org).status_code == 404

    # A bill both orgs comment on shows each org only its own discussion.
    bill_id = client.get(f"/api/watchlists/{mine['id']}", headers=member).json()["items"][0]["id"]
    client.post(f"/api/bills/{bill_id}/comments", json={"body": "Coalition-only strategy"}, headers=member)
    other_view = client.get(f"/api/bills/{bill_id}", headers=other_org).json()
    assert all(c["body"] != "Coalition-only strategy" for c in other_view["comments"])
    assert other_view["watchlists"] == [] or all(w["id"] != mine["id"] for w in other_view["watchlists"])


def test_cannot_add_items_to_another_orgs_watchlist(client, member, other_org):
    theirs = first_watchlist(client, other_org)
    resp = client.post(f"/api/watchlists/{theirs['id']}/items", json={"bill_id": 1}, headers=member)
    assert resp.status_code == 404


def test_cannot_assign_outside_organization(client, member, other_org):
    outsider = client.get("/api/auth/me", headers=other_org).json()["id"]
    resp = client.put("/api/bills/1/assignment", json={"assignee_id": outsider}, headers=member)
    assert resp.status_code == 422


# ------------------------------------------------------------------ RBAC
def test_viewer_is_read_only(client, viewer):
    wl = first_watchlist(client, viewer)
    assert client.get(f"/api/watchlists/{wl['id']}", headers=viewer).status_code == 200
    assert client.post("/api/watchlists", json={"name": "x"}, headers=viewer).status_code == 403
    assert client.post("/api/bills/1/comments", json={"body": "x"}, headers=viewer).status_code == 403
    assert client.put("/api/bills/1/note", json={"body": "x"}, headers=viewer).status_code == 403


def test_member_cannot_delete_watchlist_but_admin_can(client, member, admin):
    wid = client.post("/api/watchlists", json={"name": "Temp list"}, headers=member).json()["id"]
    assert client.delete(f"/api/watchlists/{wid}", headers=member).status_code == 403
    assert client.delete(f"/api/watchlists/{wid}", headers=admin).status_code == 204


# ------------------------------------------------------------------ collaboration
def test_watchlist_flow_notes_assignment_and_activity(client, member, admin):
    wid = client.post("/api/watchlists", json={"name": "Buildings", "description": "Decarbonization"}, headers=member).json()["id"]
    bill_id = client.get("/api/bills", params={"category": ["buildings"]}, headers=member).json()["results"][0]["id"]
    assert client.post(f"/api/watchlists/{wid}/items", json={"bill_id": bill_id, "priority": "high", "position": "support"},
                       headers=member).status_code == 201
    assert client.put(f"/api/bills/{bill_id}/note", json={"body": "Talking points: jobs, health."}, headers=member).status_code == 200

    admin_id = client.get("/api/auth/me", headers=admin).json()["id"]
    assert client.put(f"/api/bills/{bill_id}/assignment", json={"assignee_id": admin_id, "due_date": "2030-01-15"},
                      headers=member).status_code == 200
    detail = client.get(f"/api/bills/{bill_id}", headers=member).json()
    assert detail["note"]["body"].startswith("Talking points") and detail["assignment"]["assignee_id"] == admin_id

    # The assignee was notified in-app (through the Celery task) and by email.
    notes = client.get("/api/notifications", headers=admin).json()
    assert any(n["kind"] == "assignment" and n["bill_id"] == bill_id for n in notes)
    assert any(m["kind"] == "assignment" for m in client.get("/api/admin/email-outbox", headers=admin).json())
    assert any(a["id"] == bill_id for a in client.get("/api/me/assignments", headers=admin).json())

    actions = {a["action"] for a in client.get("/api/activity", headers=member).json()}
    assert {"create", "track", "edit_note", "assign"} <= actions


def test_exports(client, member):
    wl = first_watchlist(client, member)
    csv_resp = client.get(f"/api/watchlists/{wl['id']}/export.csv", headers=member)
    assert csv_resp.status_code == 200 and csv_resp.text.startswith("state,number,title")
    pdf = client.get(f"/api/watchlists/{wl['id']}/export.pdf", headers=member)
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")


def test_saved_filters_private_unless_shared(client, member, admin):
    client.post("/api/filters", json={"name": "Mine", "filters": {"state": ["CA"]}}, headers=member)
    client.post("/api/filters", json={"name": "Team", "filters": {"status": ["signed"]}, "shared": True}, headers=member)
    names = {f["name"] for f in client.get("/api/filters", headers=admin).json()}
    assert "Team" in names and "Mine" not in names


def test_dashboard_customization(client, member):
    assert client.get("/api/dashboard", headers=member).json()["widgets"][0]["type"] == "kpis"
    widgets = [{"type": "by_state", "chart": "pie"}, {"type": "my_assignments"}]
    assert client.put("/api/dashboard", json={"widgets": widgets}, headers=member).status_code == 200
    assert client.get("/api/dashboard", headers=member).json()["widgets"] == widgets
    assert client.put("/api/dashboard", json={"widgets": [{"type": "nope"}]}, headers=member).status_code == 422
    assert client.get("/api/stats", params={"group_by": "priority"}, headers=member).json()


# ------------------------------------------------------------------ background jobs
def test_status_change_notifies_watchers_respecting_preferences(client, member, viewer, other_org):
    wl = client.get(f"/api/watchlists/{first_watchlist(client, member)['id']}", headers=member).json()
    bill = next(i for i in wl["items"] if i["status"] not in ("signed", "failed", "vetoed"))
    detail = client.get(f"/api/bills/{bill['id']}", headers=member).json()

    # The viewer opts out of in-app notifications.
    client.put("/api/me/notification-preferences", headers=viewer,
               json={"email_status_changes": False, "email_weekly_summary": True, "in_app": False, "only_high_priority": False})

    nxt = feed.NEXT.get(detail["status"], "signed")
    assert feed.apply_update(detail["state"], detail["session_year"], detail["number"], nxt, "Test status change") == bill["id"]

    member_notes = client.get("/api/notifications", params={"unread_only": True}, headers=member).json()
    assert any(n["kind"] == "status_change" and n["bill_id"] == bill["id"] for n in member_notes)
    assert not any(n["bill_id"] == bill["id"] and n["kind"] == "status_change"
                   for n in client.get("/api/notifications", headers=viewer).json())
    emails = admin_sql("SELECT to_email FROM email_outbox WHERE kind = 'status_change' AND body LIKE :b",
                       b=f"%{detail['number']}%")
    recipients = {e["to_email"] for e in emails}
    assert "member@policytrack.dev" in recipients and "viewer@policytrack.dev" not in recipients

    # Applying the same status again is a no-op.
    assert feed.apply_update(detail["state"], detail["session_year"], detail["number"], nxt, "dup") is None
    assert client.post("/api/notifications/read", headers=member).status_code == 200
    assert client.get("/api/notifications", params={"unread_only": True}, headers=member).json() == []


def test_reminders_and_weekly_summary(client, member):
    past = (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat()
    client.post("/api/bills/2/reminders", json={"remind_at": past, "note": "Call the sponsor"}, headers=member)
    assert notifications.send_due_reminders() >= 1
    assert any(n["kind"] == "reminder" for n in client.get("/api/notifications", headers=member).json())
    assert notifications.send_due_reminders() == 0  # already sent

    assert notifications.weekly_summary() >= 1
    subjects = [e["subject"] for e in admin_sql("SELECT subject FROM email_outbox WHERE kind = 'weekly_summary'")]
    assert any("Clean Air Coalition" in s for s in subjects)


def test_database_roles_rls_flags(client):
    # The API role is subject to RLS; only the background worker role bypasses it.
    rows = admin_sql("SELECT rolbypassrls FROM pg_roles WHERE rolname IN ('policytrack_app', 'policytrack_worker') ORDER BY rolname")
    assert [r["rolbypassrls"] for r in rows] == [False, True]


def test_invite_member_flow(client, owner):
    token = client.post("/api/team/invitations", json={"email": "new@example.com", "role": "member"}, headers=owner).json()["token"]
    reg = client.post("/api/auth/register", json={"email": "new@example.com", "password": "LongPassword1",
                                                  "full_name": "New", "organization": "Own"}).json()
    accepted = client.post("/api/team/invitations/accept", json={"token": token},
                           headers={"Authorization": f"Bearer {reg['access_token']}"})
    assert accepted.json()["role"] == "member"
    new = {"Authorization": f"Bearer {accepted.json()['access_token']}"}
    assert first_watchlist(client, new)["name"] == first_watchlist(client, login(client, "owner@policytrack.dev"))["name"]
