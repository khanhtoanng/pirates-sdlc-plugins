"""Reserve a slot once and look up its visitor after restart."""
from contextlib import closing
import sqlite3
import sys


def reserve(database: str, slot: str, visitor: str) -> str:
    with closing(sqlite3.connect(database)) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS bookings"
                   "(slot TEXT PRIMARY KEY, visitor TEXT NOT NULL)")
        changed = db.execute("INSERT INTO bookings VALUES (?, ?) ON CONFLICT(slot) DO NOTHING",
                             (slot, visitor)).rowcount
        return "confirmed" if changed else "conflict"


if __name__ == "__main__":
    with closing(sqlite3.connect(sys.argv[1])) as db:
        row = db.execute("SELECT visitor FROM bookings WHERE slot = ?", (sys.argv[2],)).fetchone()
        print(row[0] if row else "available")
