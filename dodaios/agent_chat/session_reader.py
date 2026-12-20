"""Short session lookups must not queue behind a whole transcript or a commit."""

from __future__ import annotations

import json
import logging
import sqlite3
import threading
from _thread import LockType
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Final

log = logging.getLogger(__name__)

#: Idle read connections a reader keeps for the next caller. More callers at
#: once each open their own connection; the extra ones close when returned.
_IDLE_KEPT: Final[int] = 4


def decode_event_rows(rows: Sequence[sqlite3.Row]) -> list[dict[str, Any]]:
    """Decode ``agent_chat_events`` rows into dicts, logging corrupt JSON."""
    out: list[dict[str, Any]] = []
    for r in rows:
        try:
            payload = json.loads(r["payload"])
        except (TypeError, ValueError):
            log.warning("agent chat: corrupt event payload at seq %s", r["seq"], exc_info=True)
            payload = {}
        out.append(
            {
                "seq": int(r["seq"]),
                "ts_ms": int(r["ts_ms"]),
                "kind": r["kind"],
                "payload": payload,
            }
        )
    return out


class ReadConnection:
    """Lazy, read-only WAL connections for one class of reads, one per caller.

    Every concurrent caller takes its own connection from a small pool, so a
    reader never waits for another reader or for the writer's lock: in WAL
    mode a reader sees the last commit and the writer never blocks it. An
    in-memory database belongs to its original connection, so reads there
    still take the store's lock.
    """

    def __init__(self, path: str, writer: sqlite3.Connection, lock: LockType) -> None:
        self._uri = (
            Path(path).absolute().as_uri() + "?mode=ro" if path not in ("", ":memory:") else ""
        )
        self._writer_lock = lock
        self._writer = writer
        self._pool_lock = threading.Lock()
        self._idle: list[sqlite3.Connection] = []
        self._closed = False

    @contextmanager
    def read(self) -> Iterator[sqlite3.Connection]:
        """Keep the connection exclusive until all rows have been fetched."""
        if not self._uri:
            with self._writer_lock:
                self._check_open()
                yield self._writer
            return
        conn = self._checkout()
        reusable = False
        try:
            # A clear may commit between two reads of one logical snapshot.
            # Both reads must observe the same version of the conversation.
            with conn:
                conn.execute("BEGIN")
                yield conn
            reusable = True
        finally:
            self._checkin(conn, reusable)

    def _check_open(self) -> None:
        if self._closed:
            raise sqlite3.ProgrammingError("Cannot operate on a closed database.")

    def _checkout(self) -> sqlite3.Connection:
        with self._pool_lock:
            self._check_open()
            if self._idle:
                return self._idle.pop()
        reader = sqlite3.connect(self._uri, uri=True, check_same_thread=False)
        reader.row_factory = sqlite3.Row
        return reader

    def _checkin(self, conn: sqlite3.Connection, reusable: bool) -> None:
        """Keep a healthy connection for the next caller; close the rest."""
        with self._pool_lock:
            if reusable and not self._closed and len(self._idle) < _IDLE_KEPT:
                self._idle.append(conn)
                return
        conn.close()

    def close(self) -> None:
        with self._pool_lock:
            self._closed = True
            idle, self._idle = self._idle, []
        for conn in idle:
            conn.close()


class SessionReader(ReadConnection):
    """Keep short lookups independent of both history reads and writes."""

    def get(self, session_id: str) -> sqlite3.Row | None:
        with self.read() as conn:
            return conn.execute(
                "SELECT * FROM agent_chat_sessions WHERE session_id = ?", (session_id,)
            ).fetchone()
