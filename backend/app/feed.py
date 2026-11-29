"""Bill status feed: apply status updates to the shared catalog and notify watchers.

In production this would be fed by a legislative data provider. Here it accepts a CSV with
columns state, session_year, number, status, description[, event_date], or --demo to advance
a few random bills.

Usage:
    python -m app.feed updates.csv
    python -m app.feed --demo
"""
import csv
import random
import sys
from datetime import date

from sqlalchemy import text

from app.services.notifications import engine
from app.worker import bill_status_changed

NEXT = {"introduced": "in_committee", "in_committee": "passed_chamber", "passed_chamber": "passed_legislature",
        "passed_legislature": "signed"}
VALID = set(NEXT) | {"signed", "vetoed", "failed"}


def apply_update(state: str, session_year: int, number: str, status: str, description: str,
                 event_date: date | None = None) -> int | None:
    """Update one bill. Returns the bill id when the status actually changed."""
    if status not in VALID:
        raise ValueError(f"invalid status {status!r}")
    with engine().begin() as conn:
        bill = conn.execute(text("""SELECT id, status FROM bills WHERE state = :s AND session_year = :y AND number = :n
                                    FOR UPDATE"""), {"s": state.upper(), "y": session_year, "n": number}).mappings().first()
        if bill is None:
            raise LookupError(f"bill {state} {session_year} {number} not found")
        if bill["status"] == status:
            return None
        conn.execute(text("UPDATE bills SET status = :st, updated_at = now() WHERE id = :id"), {"st": status, "id": bill["id"]})
        conn.execute(text("""INSERT INTO bill_events (bill_id, event_date, status, description)
                             VALUES (:b, :d, :s, :t)"""),
                     {"b": bill["id"], "d": event_date or date.today(), "s": status, "t": description})
        old = bill["status"]
    # Enqueue after the transaction commits so the worker sees the new status.
    bill_status_changed.delay(bill["id"], old, status)
    return bill["id"]


def demo(count: int = 3) -> list[int]:
    with engine().connect() as conn:
        rows = conn.execute(text("SELECT state, session_year, number, status FROM bills WHERE status = ANY(:s)"),
                            {"s": list(NEXT)}).mappings().all()
    changed = []
    for b in random.sample(rows, k=min(count, len(rows))):
        new = NEXT[b["status"]]
        bid = apply_update(b["state"], b["session_year"], b["number"], new, f"Status updated to {new.replace('_', ' ')}")
        if bid:
            changed.append(bid)
    return changed


if __name__ == "__main__":
    if len(sys.argv) == 2 and sys.argv[1] == "--demo":
        print("Advanced bills:", demo())
    elif len(sys.argv) == 2:
        with open(sys.argv[1], newline="") as fh:
            for row in csv.DictReader(fh):
                apply_update(row["state"], int(row["session_year"]), row["number"], row["status"], row["description"],
                             date.fromisoformat(row["event_date"]) if row.get("event_date") else None)
        print("Feed applied.")
    else:
        print(__doc__)
