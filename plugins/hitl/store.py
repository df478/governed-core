"""Ticket stores. ``update`` is compare-and-swap on ``version``: the only way two deciders can race."""
from __future__ import annotations

import sqlite3
import threading
from typing import Protocol

from plugins.hitl.types import Conflict, Ticket, TicketState, ticket_from_json, ticket_to_json


class TicketStore(Protocol):
    def insert(self, t: Ticket) -> None: ...
    def get(self, ticket_id: str) -> Ticket | None: ...
    def find_by_request(self, request_id: str) -> Ticket | None: ...
    def update(self, t: Ticket, expected_version: int) -> None: ...
    def list(self, states: set[TicketState] | None = None) -> list[Ticket]: ...


class MemoryTicketStore:
    def __init__(self) -> None:
        self._rows: dict[str, str] = {}
        self._lock = threading.Lock()

    def insert(self, t: Ticket) -> None:
        with self._lock:
            if t.id in self._rows:
                raise Conflict(f"ticket exists: {t.id}")
            self._rows[t.id] = ticket_to_json(t)

    def get(self, ticket_id: str) -> Ticket | None:
        with self._lock:
            raw = self._rows.get(ticket_id)
        return ticket_from_json(raw) if raw else None

    def find_by_request(self, request_id: str) -> Ticket | None:
        found = [t for t in self.list() if t.request_id == request_id]
        return max(found, key=lambda t: (t.created_at, t.id)) if found else None

    def update(self, t: Ticket, expected_version: int) -> None:
        with self._lock:
            cur = self._rows.get(t.id)
            if cur is None or ticket_from_json(cur).version != expected_version:
                raise Conflict(t.id)
            t.version = expected_version + 1
            self._rows[t.id] = ticket_to_json(t)

    def list(self, states: set[TicketState] | None = None) -> list[Ticket]:
        with self._lock:
            rows = list(self._rows.values())
        out = [ticket_from_json(r) for r in rows]
        out = [t for t in out if states is None or t.state in states]
        return sorted(out, key=lambda t: (t.created_at, t.id))


class SqliteTicketStore:
    def __init__(self, path: str = ":memory:") -> None:
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._lock = threading.Lock()
        with self._lock, self._db:
            self._db.execute(
                "CREATE TABLE IF NOT EXISTS tickets (id TEXT PRIMARY KEY, request_id TEXT NOT NULL, "
                "state TEXT NOT NULL, created_at REAL NOT NULL, version INTEGER NOT NULL, data TEXT NOT NULL)"
            )
            self._db.execute("CREATE INDEX IF NOT EXISTS tickets_request ON tickets(request_id)")

    def insert(self, t: Ticket) -> None:
        try:
            with self._lock, self._db:
                self._db.execute(
                    "INSERT INTO tickets VALUES (?,?,?,?,?,?)",
                    (t.id, t.request_id, t.state.value, t.created_at, t.version, ticket_to_json(t)),
                )
        except sqlite3.IntegrityError as e:
            raise Conflict(f"ticket exists: {t.id}") from e

    def get(self, ticket_id: str) -> Ticket | None:
        with self._lock:
            row = self._db.execute("SELECT data FROM tickets WHERE id = ?", (ticket_id,)).fetchone()
        return ticket_from_json(row[0]) if row else None

    def find_by_request(self, request_id: str) -> Ticket | None:
        with self._lock:
            row = self._db.execute(
                "SELECT data FROM tickets WHERE request_id = ? ORDER BY created_at DESC, id DESC LIMIT 1",
                (request_id,),
            ).fetchone()
        return ticket_from_json(row[0]) if row else None

    def update(self, t: Ticket, expected_version: int) -> None:
        new_version = expected_version + 1
        t_copy_version = t.version
        t.version = new_version
        with self._lock, self._db:
            cur = self._db.execute(
                "UPDATE tickets SET state = ?, version = ?, data = ? WHERE id = ? AND version = ?",
                (t.state.value, new_version, ticket_to_json(t), t.id, expected_version),
            )
            if cur.rowcount != 1:
                t.version = t_copy_version
                raise Conflict(t.id)

    def list(self, states: set[TicketState] | None = None) -> list[Ticket]:
        with self._lock:
            rows = self._db.execute("SELECT data FROM tickets ORDER BY created_at, id").fetchall()
        out = [ticket_from_json(r[0]) for r in rows]
        return [t for t in out if states is None or t.state in states]
