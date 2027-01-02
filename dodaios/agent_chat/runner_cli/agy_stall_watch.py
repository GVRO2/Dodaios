"""Detect Antigravity CLI (``agy``) turns that stall silently after quota/turn errors.

``agy --output-format stream-json`` can hit ``HTTP 429 ResourceExhausted`` inside
its agent executor (for instance while running background tasks or right after
leaving plan mode) and neither emit a terminal ``result`` line nor exit. The
process stays alive polling ``fetchAvailableModels`` every few minutes until
stopped manually.

Meanwhile, ``agy`` writes a per-process glog file to
``<gemini_root>/antigravity-cli/log/cli-*.log`` identifying its own PID and
conversation id. This module watches that single file incrementally (stat-gated
offset reads off the event loop, ADR-0049), ignores recovered or unrelated
errors, and stops the hung process after a quiet grace period so ``drive.py``
surfaces the real quota error and triggers failover / limit-resume.
"""

from __future__ import annotations

import asyncio
import logging
import re
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Final

from dodaios.agent_chat.context_window_readers import _agy_gemini_roots
from dodaios.agent_chat.model_fallback import limit_from_agy_result, parse_reset

log = logging.getLogger("dodaios.agent_chat.runner_cli")

#: How often the active ``agy`` process log is checked for a stalled error.
AGY_STALL_POLL_S: Final[float] = 2.0

#: Quiet window after an unrecovered quota/turn error before stopping ``agy``.
AGY_QUOTA_STALL_GRACE_S: Final[float] = 15.0

_MAX_CANDIDATE_LOGS: Final[int] = 12
_HEADER_READ_BYTES: Final[int] = 32_768
_LOG_MTIME_SLACK_S: Final[float] = 15.0
_LOG_NAME_SLACK_S: Final[float] = 5.0

_LOG_NAME_TS_RE: Final[re.Pattern[str]] = re.compile(r"^cli-(\d{8}_\d{6})\.log$")
_PRINT_ENDED_ERR_RE: Final[re.Pattern[str]] = re.compile(
    r"^E\d{4}\s+.*?session\.go:\d+\]\s*Print mode:\s*(?:turn|run) ended with error[^:]*:\s*(.+)$"
)
_EXECUTOR_ERR_RE: Final[re.Pattern[str]] = re.compile(
    r"^E\d{4}\s+.*?(?:errorreport\.go|agentexecutor\.go|session\.go):\d+\]\s*(.+)$"
)
_QUOTA_MARKERS: Final[tuple[str, ...]] = (
    "resourceexhausted",
    "resource_exhausted",
    "individual quota reached",
    "third-party quota reached",
    "quota reached",
    "quota exceeded",
    "model_capacity_exhausted",
    "http 429",
    "code 429",
)
_LEADING_TRANSPORT_RE: Final[re.Pattern[str]] = re.compile(
    r"^(?:agent executor error:\s*)?(?:generating and executing:\s*)?"
    r"(?:transport error\s*\([^)]*\):\s*)?",
    re.IGNORECASE,
)
_TRAILING_CODE_ECHO_RE: Final[re.Pattern[str]] = re.compile(
    r":\s*[A-Z_]+\s*\(code\s+\d+\):.*$"
)
_TRUNCATED_SUFFIX: Final[str] = " (response may be truncated)"


def _is_quota_message(text: str) -> bool:
    low = text.lower()
    return any(marker in low for marker in _QUOTA_MARKERS)


def _clean_error_message(raw: str) -> str:
    msg = raw.strip()
    if msg.endswith(_TRUNCATED_SUFFIX):
        msg = msg[: -len(_TRUNCATED_SUFFIX)].strip()
    msg = _LEADING_TRANSPORT_RE.sub("", msg).strip()
    msg = _TRAILING_CODE_ECHO_RE.sub("", msg).strip()
    return msg


def _log_name_timestamp(path: Path) -> float | None:
    match = _LOG_NAME_TS_RE.match(path.name)
    if not match:
        return None
    try:
        return datetime.strptime(match.group(1), "%Y%m%d_%H%M%S").timestamp()
    except ValueError as exc:
        log.debug("agy stall watch: unparseable log timestamp %s (%s)", path.name, exc)
        return None


def _file_stat(path: Path) -> tuple[int, int]:
    try:
        st = path.stat()
        return st.st_size, st.st_mtime_ns
    except OSError as exc:
        log.debug("agy stall watch: cannot stat %s (%s)", path.name, exc)
        return 0, 0


def _read_prefix(path: Path, limit: int = _HEADER_READ_BYTES) -> str:
    try:
        with path.open("rb") as handle:
            return handle.read(limit).decode("utf-8", errors="replace")
    except OSError as exc:
        log.debug("agy stall watch: cannot read header of %s (%s)", path.name, exc)
        return ""


def _log_candidates(
    env: Mapping[str, str] | None,
    account_id: str,
    started_at: float,
) -> list[tuple[float, Path]]:
    found: list[tuple[float, Path]] = []
    cutoff = started_at - _LOG_MTIME_SLACK_S
    seen: set[Path] = set()
    for root in _agy_gemini_roots(env, account_id):
        log_dir = root / "antigravity-cli" / "log"
        if not log_dir.is_dir():
            continue
        try:
            entries = list(log_dir.glob("cli-*.log"))
        except OSError as exc:
            log.debug("agy stall watch: cannot list %s (%s)", log_dir, exc)
            continue
        for entry in entries:
            if entry in seen:
                continue
            seen.add(entry)
            try:
                mtime = entry.stat().st_mtime
            except OSError as exc:
                log.debug("agy stall watch: skipping unreadable %s (%s)", entry.name, exc)
                continue
            if mtime >= cutoff:
                found.append((mtime, entry))
    found.sort(key=lambda item: item[0], reverse=True)
    return found[:_MAX_CANDIDATE_LOGS]


def _find_agy_log(
    *,
    pid: int | None,
    vendor_session: str,
    env: Mapping[str, str] | None,
    account_id: str,
    started_at: float,
) -> Path | None:
    """Bind strictly to this turn's ``agy`` process log (PID first, session second)."""
    candidates = _log_candidates(env, account_id, started_at)
    if not candidates:
        return None
    if isinstance(pid, int) and pid > 0:
        pid_re = re.compile(rf"Starting language server process with pid {pid}\b")
        for _mtime, entry in candidates:
            if pid_re.search(_read_prefix(entry)):
                return entry
    sid = (vendor_session or "").strip()
    if not sid:
        return None
    markers = (
        f'conversationID="{sid}"',
        f"Created conversation {sid}",
        f"Streaming conversation {sid}",
        f"conversation={sid}",
    )
    name_cutoff = started_at - _LOG_NAME_SLACK_S
    for mtime, entry in candidates:
        born = _log_name_timestamp(entry)
        if (born if born is not None else mtime) < name_cutoff:
            continue
        header = _read_prefix(entry)
        if any(marker in header for marker in markers):
            return entry
    return None


@dataclass(slots=True)
class _AgyLogScanner:
    """Stat-gated incremental reader for one ``agy`` process log."""

    path: Path | None = None
    offset: int = 0
    last_stamp: tuple[int, int] = (0, 0)
    pending_error: str = ""
    pending_is_quota: bool = False

    def clear_pending(self) -> None:
        self.pending_error = ""
        self.pending_is_quota = False

    def poll(
        self,
        *,
        pid: int | None,
        vendor_session: str,
        env: Mapping[str, str] | None,
        account_id: str,
        started_at: float,
    ) -> str:
        if self.path is None:
            self.path = _find_agy_log(
                pid=pid,
                vendor_session=vendor_session,
                env=env,
                account_id=account_id,
                started_at=started_at,
            )
            if self.path is None:
                return ""
            self.offset = 0
            self.last_stamp = (0, 0)
        stamp = _file_stat(self.path)
        if stamp == (0, 0) or stamp == self.last_stamp:
            return self.pending_error
        if stamp[0] < self.offset:
            self.offset = 0
        try:
            with self.path.open("rb") as handle:
                if self.offset > 0:
                    handle.seek(self.offset)
                chunk = handle.read()
        except OSError as exc:
            log.debug("agy stall watch: cannot read %s (%s)", self.path.name, exc)
            return self.pending_error
        self.offset += len(chunk)
        self.last_stamp = stamp
        self._scan_text(chunk.decode("utf-8", errors="replace"))
        return self.pending_error

    def _scan_text(self, text: str) -> None:
        for line in text.splitlines():
            if "streamGenerateContent" in line:
                self.clear_pending()
                continue
            ended = _PRINT_ENDED_ERR_RE.match(line)
            if ended:
                cleaned = _clean_error_message(ended.group(1))
                if cleaned:
                    self.pending_error = cleaned
                    self.pending_is_quota = _is_quota_message(ended.group(1))
                continue
            exec_err = _EXECUTOR_ERR_RE.match(line)
            if exec_err and _is_quota_message(exec_err.group(1)):
                cleaned = _clean_error_message(exec_err.group(1))
                if cleaned:
                    self.pending_error = cleaned
                    self.pending_is_quota = True


def _apply_stalled_error(state: Any, error: str, *, is_quota: bool) -> None:
    state.status = "error"
    state.error = error
    if not is_quota:
        return
    signal = getattr(state, "limit", None)
    if signal is None:
        return
    limit_from_agy_result(signal, {"error_code": "RESOURCE_EXHAUSTED", "error": error})
    parsed_reset = parse_reset(error)
    if parsed_reset is not None:
        signal.resets_at = parsed_reset


async def watch_agy_quota_stall(
    handle: Any,
    proc: Any,
    state: Any,
    env: Mapping[str, str] | None,
    *,
    runner: str,
    started_at: float,
    placement: Any,
    last_activity: Callable[[], float],
    kill: Callable[[Any], None],
) -> None:
    """Stop an ``agy-cli`` process that hangs silently after a quota or turn error."""
    if runner != "agy-cli" or placement is not None:
        return
    scanner = _AgyLogScanner()
    account_id = str(getattr(handle.session, "account_id", "") or "")
    seen_error = ""
    pending_since = 0.0
    pending_activity = 0.0
    while (
        proc.returncode is None
        and not getattr(state, "saw_result", False)
        and not handle.cancel.is_set()
    ):
        await asyncio.sleep(AGY_STALL_POLL_S)
        if (
            proc.returncode is not None
            or getattr(state, "saw_result", False)
            or handle.cancel.is_set()
        ):
            return
        err = await asyncio.to_thread(
            scanner.poll,
            pid=getattr(proc, "pid", None),
            vendor_session=str(getattr(state, "vendor_session", "") or ""),
            env=env,
            account_id=account_id,
            started_at=started_at,
        )
        if not err:
            seen_error = ""
            pending_since = 0.0
            continue
        now_activity = last_activity()
        if err != seen_error or pending_since == 0.0:
            seen_error = err
            pending_since = time.monotonic()
            pending_activity = now_activity
            continue
        if now_activity > pending_activity:
            scanner.clear_pending()
            seen_error = ""
            pending_since = 0.0
            continue
        if time.monotonic() - pending_since >= AGY_QUOTA_STALL_GRACE_S:
            _apply_stalled_error(state, err, is_quota=scanner.pending_is_quota)
            log.warning(
                "agent chat %s: agy-cli stalled after quota/turn error (%s); stopping hung process",
                handle.turn_id,
                err[:180],
            )
            kill(proc)
            return
