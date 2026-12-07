"""SQLite persistence for scenario revisions and idempotent mutations."""
from __future__ import annotations

import json
import secrets
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS scenarios (
  id TEXT PRIMARY KEY,
  title TEXT NOT NULL,
  created_at TEXT NOT NULL,
  latest_revision INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS revisions (
  scenario_id TEXT NOT NULL REFERENCES scenarios(id),
  revision INTEGER NOT NULL,
  parent_revision INTEGER,
  op TEXT NOT NULL,
  created_at TEXT NOT NULL,
  snapshot TEXT NOT NULL,
  PRIMARY KEY (scenario_id, revision)
);
CREATE TABLE IF NOT EXISTS idempotency (
  scenario_id TEXT NOT NULL,
  key TEXT NOT NULL,
  response TEXT NOT NULL,
  PRIMARY KEY (scenario_id, key)
);
"""


class Conflict(Exception):
    def __init__(self, latest: int):
        super().__init__(f"Scenario is at revision {latest}")
        self.latest = latest


class NotFound(Exception):
    pass


def now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


class Store:
    def __init__(self, path: Path | str):
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(path), check_same_thread=False, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL" if str(path) != ":memory:" else "PRAGMA journal_mode=MEMORY")
        self.db.executescript(SCHEMA)
        self.lock = threading.Lock()

    def _tx(self):
        store = self

        class Tx:
            def __enter__(self):
                store.lock.acquire()
                store.db.execute("BEGIN IMMEDIATE")
                return store.db

            def __exit__(self, kind, *_):
                try:
                    store.db.execute("ROLLBACK" if kind else "COMMIT")
                finally:
                    store.lock.release()
                return False

        return Tx()

    def create(self, title: str, op: str, snapshot: dict) -> dict:
        sid = secrets.token_hex(5)
        stamp = now()
        snap = {**snapshot, "scenario_id": sid, "revision": 1, "parent_revision": None, "op": op, "created_at": stamp}
        with self._tx() as db:
            db.execute("INSERT INTO scenarios VALUES (?,?,?,1)", (sid, title, stamp))
            db.execute("INSERT INTO revisions VALUES (?,?,?,?,?,?)", (sid, 1, None, op, stamp, json.dumps(snap)))
        return snap

    def get(self, sid: str, revision: int | None = None) -> dict:
        with self.lock:
            row = self.db.execute("SELECT latest_revision FROM scenarios WHERE id=?", (sid,)).fetchone()
            if not row:
                raise NotFound(sid)
            rev = row["latest_revision"] if revision is None else revision
            snap = self.db.execute("SELECT snapshot FROM revisions WHERE scenario_id=? AND revision=?",
                                   (sid, rev)).fetchone()
        if not snap:
            raise NotFound(f"{sid}@{rev}")
        result = json.loads(snap["snapshot"])
        result["latest_revision"] = row["latest_revision"]
        return result

    def revisions(self, sid: str) -> list[dict]:
        with self.lock:
            rows = self.db.execute(
                "SELECT revision, parent_revision, op, created_at, snapshot FROM revisions "
                "WHERE scenario_id=? ORDER BY revision DESC", (sid,)).fetchall()
        if not rows:
            raise NotFound(sid)
        out = []
        for r in rows:
            snap = json.loads(r["snapshot"])
            out.append({"revision": r["revision"], "parent_revision": r["parent_revision"], "op": r["op"],
                        "created_at": r["created_at"], "seed": snap.get("seed"),
                        "hub_count": len(snap.get("hubs", [])), "order_count": len(snap.get("orders") or []),
                        "source": snap.get("source", {}).get("kind")})
        return out

    def list(self, limit: int = 20) -> list[dict]:
        """Scenarios, most recently changed first, with hub count and last-change time."""
        with self.lock:
            rows = self.db.execute(
                "SELECT s.id, s.title, s.created_at, s.latest_revision, r.created_at AS updated_at, r.snapshot "
                "FROM scenarios s JOIN revisions r ON r.scenario_id = s.id AND r.revision = s.latest_revision "
                "ORDER BY r.rowid DESC LIMIT ?", (limit,)).fetchall()
        out = []
        for r in rows:
            item = {k: r[k] for k in ("id", "title", "created_at", "latest_revision", "updated_at")}
            snap = json.loads(r["snapshot"])
            item["hub_count"] = len(snap.get("hubs", []))
            item["order_count"] = len(snap.get("orders") or [])
            out.append(item)
        return out

    def rename(self, sid: str, title: str) -> None:
        with self._tx() as db:
            if db.execute("UPDATE scenarios SET title=? WHERE id=?", (title, sid)).rowcount == 0:
                raise NotFound(sid)

    def delete(self, sid: str) -> None:
        """Remove a scenario with all of its revisions and idempotency records."""
        with self._tx() as db:
            if not db.execute("SELECT 1 FROM scenarios WHERE id=?", (sid,)).fetchone():
                raise NotFound(sid)
            db.execute("DELETE FROM revisions WHERE scenario_id=?", (sid,))
            db.execute("DELETE FROM idempotency WHERE scenario_id=?", (sid,))
            db.execute("DELETE FROM scenarios WHERE id=?", (sid,))

    def idempotent(self, sid: str, key: str | None) -> dict | None:
        if not key:
            return None
        with self.lock:
            row = self.db.execute("SELECT response FROM idempotency WHERE scenario_id=? AND key=?",
                                  (sid, key)).fetchone()
        return json.loads(row["response"]) if row else None

    def append(self, sid: str, expected: int, op: str, snapshot: dict, key: str | None = None) -> dict:
        """Atomically add revision expected+1; raise Conflict if another write got there first."""
        with self._tx() as db:
            if key:
                row = db.execute("SELECT response FROM idempotency WHERE scenario_id=? AND key=?",
                                 (sid, key)).fetchone()
                if row:
                    return json.loads(row["response"])
            row = db.execute("SELECT latest_revision FROM scenarios WHERE id=?", (sid,)).fetchone()
            if not row:
                raise NotFound(sid)
            if row["latest_revision"] != expected:
                raise Conflict(row["latest_revision"])
            rev = expected + 1
            stamp = now()
            snap = {**snapshot, "scenario_id": sid, "revision": rev, "parent_revision": expected,
                    "op": op, "created_at": stamp}
            db.execute("INSERT INTO revisions VALUES (?,?,?,?,?,?)", (sid, rev, expected, op, stamp, json.dumps(snap)))
            db.execute("UPDATE scenarios SET latest_revision=? WHERE id=?", (rev, sid))
            if key:
                db.execute("INSERT INTO idempotency VALUES (?,?,?)", (sid, key, json.dumps(snap)))
        snap["latest_revision"] = rev
        return snap
