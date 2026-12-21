"""Blob-offload integration for the fork's agent-chat store."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Sequence
from typing import Any

from dodaios.agent_chat import blob_offload, session_reader


class BlobStoreMixin:
    """Hydration and paged history reads for :class:`AgentChatStore`."""

    blobs: blob_offload.BlobStore | None
    _scans: session_reader.ReadConnection

    def preload_events(self, session_id: str) -> list[dict[str, Any]] | None:
        """Return only a complete, small visible transcript for speculative reads."""
        with self._history.read() as conn:
            floor = session_reader.cleared_seq(conn, session_id)
            if conn.execute(
                "SELECT 1 FROM agent_chat_events WHERE session_id = ? AND seq >= ? "
                "ORDER BY seq LIMIT 1 OFFSET 128", (session_id, floor),
            ).fetchone():
                return None
            rows = conn.execute(
                "SELECT seq, ts_ms, kind, CASE WHEN length(CAST(payload AS BLOB)) <= ? "
                "THEN CAST(payload AS BLOB) END AS payload FROM agent_chat_events "
                "WHERE session_id = ? AND seq >= ? ORDER BY seq LIMIT 128",
                (512 * 1024, session_id, floor),
            ).fetchall()
            remaining = 512 * 1024
            for row in rows:
                payload = row["payload"]
                if payload is None or len(payload) > remaining or b'"_blobs"' in payload:
                    return None
                remaining -= len(payload)
        return self._decode_event_rows(rows)

    def _decode_event_rows(
        self, rows: Sequence[sqlite3.Row], *, hydrate: bool = True
    ) -> list[dict[str, Any]]:
        """Events from rows; ``hydrate=False`` leaves offloaded text as its preview."""
        out: list[dict[str, Any]] = []
        for r in rows:
            try:
                payload = json.loads(r["payload"])
            except (TypeError, ValueError):
                session_reader.log.warning(
                    "agent chat: corrupt event payload at seq %s", r["seq"], exc_info=True
                )
                payload = {}
            if hydrate and isinstance(payload, dict):
                payload = blob_offload.hydrate(payload, self.blobs)
            out.append(
                {
                    "seq": int(r["seq"]),
                    "ts_ms": int(r["ts_ms"]),
                    "kind": r["kind"],
                    "payload": payload,
                }
            )
        return out

    def snapshot_page(self, session_id: str, after: int, through: int) -> tuple[str, int]:
        """Encode one bounded history page, hydrating any offloaded payload text."""
        parts: list[str] = []
        size = 0
        with self._scans.read() as conn:
            cursor = conn.execute(
                "SELECT seq, json_object('seq', seq, 'ts_ms', ts_ms, 'kind', kind, "
                "'payload', json(CASE WHEN json_valid(payload) THEN payload ELSE '{}' END)) "
                "FROM agent_chat_events WHERE session_id = ? AND seq > ? AND seq <= ? "
                "AND seq >= (SELECT cleared_seq FROM agent_chat_sessions WHERE session_id = ?) "
                "ORDER BY seq LIMIT 96",
                (session_id, after, through, session_id),
            )
            try:
                for seq, event in cursor:
                    event = blob_offload.hydrate_json(event, self.blobs)
                    parts.append(event)
                    after = seq
                    size += len(event)
                    if size >= 512 * 1024:
                        break
            finally:
                cursor.close()
        if not parts:
            return "", after
        return '{"type":"history","events":[' + ",".join(parts) + "]}", after
