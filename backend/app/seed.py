"""Load a sample bill catalog, two demo organizations and their workspaces.

All bills, legislators and votes are FICTIONAL SAMPLE DATA (state codes are real).
Usage:  python -m app.seed
"""
import random
from datetime import date, timedelta

from sqlalchemy import create_engine, text

from app.core.config import settings
from app.core.security import hash_password

STATES = ["CA", "CO", "NY", "WA", "MI", "AZ"]
TOPICS = {
    "clean_energy": ["Community Solar Expansion Act", "100% Clean Electricity Standard", "Offshore Wind Procurement Act",
                     "Grid Storage Incentives Act", "Utility Rate Reform for Renewables"],
    "transportation": ["Zero-Emission Vehicle Rebate Program", "Electric School Bus Transition Act", "Transit Capital Investment Act",
                       "Clean Fuel Standard Act"],
    "buildings": ["Building Decarbonization Act", "Heat Pump Incentive Program", "Benchmarking and Disclosure Act"],
    "climate_resilience": ["Wildfire Smoke Protection Act", "Coastal Resilience Fund", "Urban Heat Island Mitigation Act"],
    "environmental_justice": ["Frontline Communities Investment Act", "Cumulative Pollution Burden Act"],
    "agriculture": ["Soil Carbon Sequestration Incentives", "Methane Reduction in Agriculture Act"],
}
FLOW = ["introduced", "in_committee", "passed_chamber", "passed_legislature", "signed"]
FIRST = ["Ana", "Ben", "Chloe", "Diego", "Erin", "Farah", "Gavin", "Hiro", "Isla", "Jon", "Kira", "Leo", "Mina", "Nate", "Omar", "Paula"]
LAST = ["Abbott", "Banerjee", "Castillo", "Dunn", "Easton", "Ferris", "Gomez", "Hale", "Ito", "Joyce", "Khan", "Lowe", "Moreno", "Nash", "Ortiz", "Park"]
DEMO_PASSWORD = "Password123!"


def seed(admin_url: str | None = None) -> None:
    rng = random.Random(11)
    engine = create_engine(admin_url or settings.admin_database_url, future=True)
    with engine.begin() as conn:
        if conn.execute(text("SELECT count(*) FROM bills")).scalar_one():
            print("Seed data already present; skipping.")
            return
        legislators = {}
        for state in STATES:
            legislators[state] = [conn.execute(
                text("INSERT INTO legislators (name, party, state) VALUES (:n, :p, :s) RETURNING id"),
                {"n": f"{rng.choice(FIRST)} {rng.choice(LAST)}", "p": rng.choice(["D", "R"]), "s": state}).scalar_one()
                for _ in range(8)]

        bills = []
        for state in STATES:
            num = 100
            for category, titles in TOPICS.items():
                for title in titles:
                    if rng.random() < 0.35:
                        continue
                    num += rng.randint(5, 60)
                    depth = rng.choices(range(5), weights=[20, 30, 20, 12, 18])[0]
                    status = FLOW[depth]
                    if depth == 1 and rng.random() < 0.2:
                        status = "failed"
                    introduced = date(2025, 1, 8) + timedelta(days=rng.randint(0, 80))
                    number = f"{'AB' if state == 'CA' else 'HB'} {num}"
                    bid = conn.execute(text("""
                        INSERT INTO bills (state, number, title, summary, category, status, session_year, introduced_on)
                        VALUES (:s, :n, :t, :sum, :c, :st, 2025, :d) RETURNING id"""),
                        {"s": state, "n": number, "t": title, "c": category, "st": status, "d": introduced,
                         "sum": f"Sample bill. The {title} sets new {category.replace('_', ' ')} requirements, funds "
                                f"implementation through state agencies and requires annual progress reporting."}).scalar_one()
                    bills.append(bid)
                    for i, lid in enumerate(rng.sample(legislators[state], k=rng.randint(1, 3))):
                        conn.execute(text("INSERT INTO bill_sponsors VALUES (:b, :l, :p)"), {"b": bid, "l": lid, "p": i == 0})
                    day = introduced
                    steps = FLOW[: depth + 1] + (["failed"] if status == "failed" else [])
                    for step in steps:
                        conn.execute(text("""INSERT INTO bill_events (bill_id, event_date, status, description, created_at)
                                             VALUES (:b, :d, :s, :t, :d)"""),
                                     {"b": bid, "d": day, "s": step, "t": {
                                         "introduced": "Introduced and referred to committee", "in_committee": "Committee hearing held",
                                         "passed_chamber": "Passed House", "passed_legislature": "Passed Senate",
                                         "signed": "Signed by the Governor", "failed": "Failed in committee"}[step]})
                        if step in ("passed_chamber", "passed_legislature"):
                            yes = rng.randint(41, 70)
                            conn.execute(text("""INSERT INTO bill_votes (bill_id, vote_date, chamber, yes, no, passed)
                                                 VALUES (:b, :d, :c, :y, :n, true)"""),
                                         {"b": bid, "d": day, "c": "House" if step == "passed_chamber" else "Senate", "y": yes, "n": 80 - yes})
                        day += timedelta(days=rng.randint(7, 25))

        pw = hash_password(DEMO_PASSWORD)
        orgs = {
            "Clean Air Coalition": [("owner@policytrack.dev", "Olivia Owner", "owner"), ("admin@policytrack.dev", "Andre Admin", "admin"),
                                    ("member@policytrack.dev", "Maya Member", "member"), ("viewer@policytrack.dev", "Victor Viewer", "viewer")],
            "Green Futures Network": [("other@policytrack.dev", "Noor Other", "owner")],
        }
        for org_name, people in orgs.items():
            org_id = conn.execute(text("INSERT INTO organizations (name) VALUES (:n) RETURNING id"), {"n": org_name}).scalar_one()
            ids = []
            for email, name, role in people:
                uid = conn.execute(text("INSERT INTO users (email, password_hash, full_name) VALUES (:e, :p, :n) RETURNING id"),
                                   {"e": email, "p": pw, "n": name}).scalar_one()
                conn.execute(text("INSERT INTO memberships (org_id, user_id, role) VALUES (:o, :u, :r)"), {"o": org_id, "u": uid, "r": role})
                ids.append(uid)
            for wl_name, desc in [("Priority: Clean Energy", "Bills we are actively lobbying on"),
                                  ("Transportation Watch", "Monitoring EV and transit legislation")]:
                wl = conn.execute(text("""INSERT INTO watchlists (org_id, name, description, created_by)
                                          VALUES (:o, :n, :d, :u) RETURNING id"""),
                                  {"o": org_id, "n": wl_name, "d": desc, "u": ids[0]}).scalar_one()
                for bid in rng.sample(bills, k=6):
                    conn.execute(text("""INSERT INTO watchlist_items (watchlist_id, bill_id, org_id, priority, position, added_by)
                                         VALUES (:w, :b, :o, :p, :pos, :u) ON CONFLICT DO NOTHING"""),
                                 {"w": wl, "b": bid, "o": org_id, "p": rng.choice(["low", "medium", "high"]),
                                  "pos": rng.choice(["support", "oppose", "monitor"]), "u": ids[0]})
            first_bill = conn.execute(text("SELECT bill_id FROM watchlist_items WHERE org_id = :o LIMIT 1"), {"o": org_id}).scalar_one()
            conn.execute(text("INSERT INTO comments (org_id, bill_id, user_id, body) VALUES (:o, :b, :u, :t)"),
                         {"o": org_id, "b": first_bill, "u": ids[0], "t": f"{org_name}: let's prepare testimony for the committee hearing."})
    engine.dispose()
    print(f"Seeded {len(bills)} bills across {len(STATES)} states and demo organizations (password: {DEMO_PASSWORD}).")


if __name__ == "__main__":
    seed()
