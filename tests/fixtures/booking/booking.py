"""Small offline fixture. One reservation per slot, persistent across connections."""
from contextlib import closing
import sqlite3
import sys


def reserve(database: str, slot: str, visitor: str) -> str:
    with closing(sqlite3.connect(database)) as db, db:
        changed = db.execute("INSERT INTO bookings VALUES (?, ?) ON CONFLICT(slot) DO NOTHING",
                             (slot, visitor)).rowcount
        return "confirmed" if changed else "conflict"


if __name__ == "__main__":
    with closing(sqlite3.connect(sys.argv[1])) as db:
        row = db.execute("SELECT visitor FROM bookings WHERE slot = ?", (sys.argv[2],)).fetchone()
        print(row[0])
