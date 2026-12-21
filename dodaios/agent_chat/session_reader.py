"""Short session lookups must not queue behind a whole transcript or a commit."""

from __future__ import annotations

import json
import logging
import sqlite3
import threading
from _thread import LockType
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Final

log = logging.getLogger(__name__)

#: Idle read connections a reader keeps for the next caller. More callers at
#: once each open their own connection; the extra ones close when returned.
_IDLE_KEPT: Final[int] = 4



def cleared_seq(conn: sqlite3.Connection, session_id: str) -> int:
    """The seq the session's conversation starts at, 0 = its first event."""
    row = conn.execute(
        "SELECT cleared_seq FROM agent_chat_sessions WHERE session_id = ?", (session_id,)
    ).fetchone()
    return int(row[0] or 0) if row is not None else 0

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

    def __init__(
        self, path: str, writer: sqlite3.Connection, lock: LockType,
        fold: Callable[[Any], str] | None = None,
    ) -> None:
        self._uri = (
            Path(path).absolute().as_uri() + "?mode=ro" if path not in ("", ":memory:") else ""
        )
        self._writer_lock = lock
        self._writer = writer
        self._fold = fold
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
        if self._fold is not None:
            reader.create_function("dodaios_fold", 1, self._fold, deterministic=True)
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

    def __init__(self, path: str, writer: sqlite3.Connection, lock: LockType) -> None:
        super().__init__(path, writer, lock)
        self.opening_cache: dict[tuple[str, int], tuple[str, str]] = {}
        self._cache_lock = threading.Lock()
        self._generation = 0

    @property
    def generation(self) -> int:
        """Read before a read starts; :meth:`remember` refuses a value read before a forget."""
        return self._generation

    def cached(self, key: tuple[str, int]) -> tuple[str, str] | None:
        with self._cache_lock:
            return self.opening_cache.get(key)

    def remember(self, key: tuple[str, int], titles: tuple[str, str], generation: int) -> None:
        """Cache titles read in a transaction that began at ``generation``.

        Readers run in parallel, so one may still hold a row a delete has
        already removed. Its result must not outlive that delete.
        """
        with self._cache_lock:
            if generation != self._generation:
                return
            if len(self.opening_cache) >= 2048:
                self.opening_cache.clear()
            self.opening_cache[key] = titles

    def forget(self, session_id: str) -> None:
        """Called under the writer lock, after the commit. Private databases never cache titles."""
        if self._uri:
            with self._cache_lock:
                self._generation += 1
                for key in [k for k in self.opening_cache if k[0] == session_id]:
                    del self.opening_cache[key]

    def get(self, session_id: str) -> sqlite3.Row | None:
        with self.read() as conn:
            return conn.execute(
                "SELECT * FROM agent_chat_sessions WHERE session_id = ?", (session_id,)
            ).fetchone()


class HistoryReader(ReadConnection):
    """Transcript reads get their own pool, so a long history page never
    makes a one-row session lookup wait, nor the other way around."""
