"""A small local audit journal. No telemetry, command lines or file contents."""
from datetime import datetime, timedelta, timezone
from contextlib import closing
import sqlite3
from pathlib import Path
from safeops.common import json_text, utc_now


class HistoryStore:
    def __init__(self, data_dir: Path, retention_days=30):
        self.path = Path(data_dir) / "history.sqlite3"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self.connect()) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS history (
                id INTEGER PRIMARY KEY, timestamp TEXT NOT NULL, operation TEXT NOT NULL,
                target TEXT NOT NULL, result TEXT NOT NULL, success INTEGER NOT NULL,
                details TEXT NOT NULL)""")
        self.prune(retention_days)

    def connect(self):
        # A connection per call also permits worker-thread writes.
        return sqlite3.connect(self.path, timeout=10)

    def record(self, operation, target="", result="Completed", success=True, details=None):
        with closing(self.connect()) as db, db:
            cursor = db.execute(
                "INSERT INTO history(timestamp,operation,target,result,success,details) VALUES (?,?,?,?,?,?)",
                (utc_now(), str(operation), str(target), str(result), int(success), json_text(details or {})),
            )
            return cursor.lastrowid

    def list(self, limit=500, search=""):
        with closing(self.connect()) as db, db:
            db.row_factory = sqlite3.Row
            rows = db.execute(
                "SELECT * FROM history WHERE operation LIKE ? OR target LIKE ? OR result LIKE ? "
                "ORDER BY id DESC LIMIT ?", (f"%{search}%",) * 3 + (min(max(int(limit), 1), 10000),),
            ).fetchall()
        return [dict(row, success=bool(row["success"])) for row in rows]

    def prune(self, days):
        if not 1 <= int(days) <= 365:
            raise ValueError("Invalid history retention.")
        cutoff = (datetime.now(timezone.utc) - timedelta(days=int(days))).isoformat(timespec="seconds")
        with closing(self.connect()) as db, db:
            db.execute("DELETE FROM history WHERE timestamp < ?", (cutoff,))
