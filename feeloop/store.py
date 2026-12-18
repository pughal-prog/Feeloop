"""SQLite store: cases, audit trail, idempotency keys, ledger postings, outbox, webhook events."""
from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS cases (ref TEXT PRIMARY KEY, run_id TEXT, action TEXT, status TEXT, body TEXT);
CREATE TABLE IF NOT EXISTS audit (id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, run_id TEXT, ref TEXT,
                                  event TEXT, detail TEXT);
CREATE TABLE IF NOT EXISTS idempotency (key TEXT PRIMARY KEY, ts TEXT, result TEXT);
CREATE TABLE IF NOT EXISTS ledger_postings (id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, ref TEXT,
                                  student_id TEXT, demand_id TEXT, amount REAL, kind TEXT);
CREATE TABLE IF NOT EXISTS outbox (id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, ref TEXT, channel TEXT,
                                  recipient TEXT, message TEXT, message_ta TEXT, student_id TEXT, kind TEXT);
CREATE TABLE IF NOT EXISTS webhook_events (event_id TEXT PRIMARY KEY, ts TEXT, event TEXT, payload TEXT);
CREATE TABLE IF NOT EXISTS runs (run_id TEXT PRIMARY KEY, ts TEXT, summary TEXT);
"""


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Store:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self.db = sqlite3.connect(self.path, check_same_thread=False)
        self.db.executescript(SCHEMA)

    def q(self, sql: str, args=()) -> list:
        """Thread-safe read: the API serves requests from a thread pool on one connection."""
        with self._lock:
            return self.db.execute(sql, args).fetchall()

    def reset(self, keep_idempotency: bool = True):
        with self._lock:
            for t in ("cases", "audit", "ledger_postings", "outbox"):
                self.db.execute(f"DELETE FROM {t}")
            if not keep_idempotency:
                self.db.execute("DELETE FROM idempotency")
            self.db.commit()

    def audit(self, run_id: str, ref: str, event: str, detail):
        with self._lock:
            self.db.execute("INSERT INTO audit (ts, run_id, ref, event, detail) VALUES (?,?,?,?,?)",
                            (now(), run_id, ref, event, json.dumps(detail, default=str)))
            self.db.commit()

    def idem_get(self, key: str):
        row = next(iter(self.q("SELECT result FROM idempotency WHERE key=?", (key,))), None)
        return json.loads(row[0]) if row else None

    def idem_put(self, key: str, result):
        with self._lock:
            self.db.execute("INSERT OR REPLACE INTO idempotency VALUES (?,?,?)",
                            (key, now(), json.dumps(result, default=str)))
            self.db.commit()

    def post(self, ref, student_id, demand_id, amount, kind):
        with self._lock:
            self.db.execute("INSERT INTO ledger_postings (ts, ref, student_id, demand_id, amount, kind) "
                            "VALUES (?,?,?,?,?,?)", (now(), ref, student_id, demand_id, amount, kind))
            self.db.commit()

    def outbox(self, ref, channel, recipient, message, message_ta="", student_id="", kind=""):
        with self._lock:
            self.db.execute("INSERT INTO outbox (ts, ref, channel, recipient, message, message_ta, student_id, kind) "
                            "VALUES (?,?,?,?,?,?,?,?)",
                            (now(), ref, channel, recipient, message, message_ta, student_id, kind))
            self.db.commit()

    def runs(self, limit=20):
        return [json.loads(r[0]) | {"ts": r[1]} for r in
                self.q("SELECT summary, ts FROM runs ORDER BY rowid DESC LIMIT ?", (limit,))]

    def recent_audit(self, limit=200):
        return [{"ts": r[0], "ref": r[1], "event": r[2], "detail": json.loads(r[3])} for r in
                self.q("SELECT ts, ref, event, detail FROM audit ORDER BY id DESC LIMIT ?", (limit,))]

    def postings(self, student_id=None):
        q = "SELECT ts, ref, student_id, demand_id, amount, kind FROM ledger_postings"
        args = ()
        if student_id:
            q += " WHERE student_id=?"
            args = (student_id,)
        return [dict(zip(["ts", "ref", "student_id", "demand_id", "amount", "kind"], r))
                for r in self.q(q + " ORDER BY id", args)]

    def save_case(self, run_id: str, case: dict):
        with self._lock:
            self.db.execute("INSERT OR REPLACE INTO cases VALUES (?,?,?,?,?)",
                            (case["ref"], run_id, case["action"], case["execution"]["status"],
                             json.dumps(case, default=str)))
            self.db.commit()

    def get_case(self, ref: str):
        row = next(iter(self.q("SELECT body FROM cases WHERE ref=?", (ref,))), None)
        return json.loads(row[0]) if row else None

    def cases(self):
        return [json.loads(r[0]) for r in self.q("SELECT body FROM cases ORDER BY rowid")]

    def save_run(self, run_id: str, summary: dict):
        with self._lock:
            self.db.execute("INSERT OR REPLACE INTO runs VALUES (?,?,?)", (run_id, now(), json.dumps(summary)))
            self.db.commit()

    def last_run(self):
        row = next(iter(self.q("SELECT summary FROM runs ORDER BY rowid DESC LIMIT 1")), None)
        return json.loads(row[0]) if row else None

    def audit_for(self, ref: str):
        return [{"ts": r[0], "event": r[1], "detail": json.loads(r[2])} for r in
                self.q("SELECT ts, event, detail FROM audit WHERE ref=? ORDER BY id", (ref,))]

    def webhook_seen(self, event_id: str) -> bool:
        return bool(self.q("SELECT 1 FROM webhook_events WHERE event_id=?", (event_id,)))

    def webhook_save(self, event_id: str, event: str, payload: dict):
        with self._lock:
            self.db.execute("INSERT OR IGNORE INTO webhook_events VALUES (?,?,?,?)",
                            (event_id, now(), event, json.dumps(payload)))
            self.db.commit()
