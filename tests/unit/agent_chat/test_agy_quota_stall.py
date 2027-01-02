"""Regression tests for orchestrated agents hanging on quota exhaustion.

Covers the two real production hangs from sessions #08c302 and #c0416b:

1. #08c302: ``agy-cli`` printed its terminal ``result`` line with an HTTP 429
   quota error and then hung during shutdown (``Background tasks did not stop``).
   Without ``saw_result`` on ``_AgyState``, ``drive.py`` waited for process exit
   forever instead of settling and handing off to failover.
2. #c0416b: ``agy-cli`` hit ``HTTP 429 Individual quota reached`` inside its
   executor and stayed alive polling without ever emitting ``result`` or exiting.
   ``agy_stall_watch`` reads the exact per-process log (PID-bound first, then
   conversation-id fallback), surfaces the real quota error with its parsed
   reset timestamp, and stops the hung process so failover takes over.
3. Runner parity (``_CodexState`` / ``_CursorState`` ``saw_result``) and bounded
   hurried reaping when a lingering CLI spams stderr while the next turn waits.
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from dodaios.agent_chat import model_fallback as mf
from dodaios.agent_chat import provider_failover as pf
from dodaios.agent_chat import runner_cli as rc
from dodaios.agent_chat.runner_api import TurnHandle
from dodaios.agent_chat.runner_cli import agy_stall_watch as watch
from dodaios.agent_chat.runner_cli import reap
from dodaios.agent_chat.store import AgentChatSession
from dodaios.core.process_utils import NO_WINDOW_CREATIONFLAGS


@dataclass
class _FakeAccount:
    id: str
    platform: str
    label: str = "Main"


@dataclass
class _FakeSnapshot:
    account: _FakeAccount
    connected: bool = True
    mode: str = "subscription"


def _script_argv(tmp_path: Path, name: str, source: str) -> list[str]:
    script = tmp_path / name
    script.write_text(source, encoding="utf-8")
    return [sys.executable, str(script)]


def _make_session(
    tmp_path: Path,
    *,
    session_id: str = "s-quota",
    provider: str = "antigravity",
    model: str = "gemini-pro-orchestrator-neon",
    surface: str = "agent",
) -> AgentChatSession:
    return AgentChatSession(
        session_id=session_id,
        title="",
        provider=provider,
        model=model,
        effort="",
        cwd=str(tmp_path),
        permission_mode="skip-permissions",
        vendor_session=None,
        created_ms=0,
        updated_ms=0,
        message_count=0,
        preview="",
        surface=surface,
    )


def _make_handle(
    session: AgentChatSession,
    events: list[dict[str, Any]],
    *,
    turn_id: str = "t-quota",
) -> TurnHandle:
    async def emit(ev: dict[str, Any]) -> None:
        events.append(ev)

    async def ask(*_args: Any) -> str:
        return "deny"

    return TurnHandle(
        session=session,
        turn_id=turn_id,
        emit=emit,
        request_approval=ask,
        cancel=asyncio.Event(),
    )


async def _spawn_fake(
    argv: list[str], env: dict[str, str], cwd: Path
) -> asyncio.subprocess.Process:
    return await asyncio.create_subprocess_exec(
        *argv,
        cwd=str(cwd),
        env=env,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        creationflags=NO_WINDOW_CREATIONFLAGS,
    )


def _patch_failover_env(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    *,
    order: list[str] | None = None,
) -> None:
    monkeypatch.setattr(pf, "_state_path", lambda: tmp_path / "provider_failover_state.json")
    pf.reset(clear_disk=True)
    mf.reset()
    ide = SimpleNamespace(
        provider_failover=True,
        provider_failover_order=order or ["antigravity", "codex"],
        provider_failover_thresholds={},
        provider_failover_weekly_thresholds={},
        provider_failover_return_policy="stay",
        provider_failover_wait_if_reset_under_s=0,
    )
    monkeypatch.setattr(pf, "_ide_config", lambda: ide)
    monkeypatch.setattr(
        pf,
        "_collect_usage_for_platforms",
        lambda _platforms: {},
    )
    monkeypatch.setattr(
        pf,
        "_subscription_platforms",
        lambda: list(order or ["antigravity", "codex"]),
    )
    monkeypatch.setattr(
        pf,
        "_has_connected_subscription",
        lambda platform: platform in {"antigravity", "codex"},
    )
    monkeypatch.setattr(pf, "capture_git_checkpoint", lambda *_a: "")
    monkeypatch.setattr(pf, "target_model_for", lambda *_a: "gpt-6.2-sol")
    monkeypatch.setattr(
        rc,
        "_account_env",
        lambda *_a: dict(os.environ),
    )
    monkeypatch.setattr(rc, "read_agy_models_for_turn", lambda *_a, **_kw: [])
    monkeypatch.setattr(
        rc,
        "read_codex_models",
        lambda *_a, **_kw: [{"id": "gpt-6.2-sol", "efforts": ["high"]}],
    )


# ------------------------------------------------------------ runner parity


def test_saw_result_and_answer_settled_parity_across_runners() -> None:
    agy = rc._AgyState(turn_id="t1")
    assert not rc._answer_settled(agy)
    rc.translate_agy_line({"event": "init", "conversation_id": "c1"}, agy)
    assert not rc._answer_settled(agy)
    rc.translate_agy_line(
        {
            "event": "result",
            "status": "ERROR",
            "error": "Individual quota reached. Resets in 2h20m12s.",
        },
        agy,
    )
    assert agy.saw_result is True
    assert rc._answer_settled(agy)

    codex = rc._CodexState(turn_id="t2")
    assert not rc._answer_settled(codex)
    rc.translate_codex_line({"type": "error", "message": "temporary issue"}, codex)
    assert codex.saw_result is False
    assert not rc._answer_settled(codex)
    rc.translate_codex_line(
        {"type": "turn.failed", "error": {"message": "Usage limit exceeded"}},
        codex,
    )
    assert codex.saw_result is True
    assert rc._answer_settled(codex)

    codex_ok = rc._CodexState(turn_id="t3")
    rc.translate_codex_line({"type": "turn.completed", "usage": {}}, codex_ok)
    assert codex_ok.saw_result is True
    assert rc._answer_settled(codex_ok)

    cursor = rc._CursorState(turn_id="t4")
    assert not rc._answer_settled(cursor)
    rc.translate_cursor_line(
        {"type": "result", "subtype": "error", "is_error": True, "result": "quota"},
        cursor,
    )
    assert cursor.saw_result is True
    assert rc._answer_settled(cursor)


# ----------------------------------------------------- #08c302 regression


@pytest.mark.asyncio
async def test_08c302_agy_error_result_with_hung_shutdown_settles_and_kills_immediately(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(rc, "_RESULT_EXIT_GRACE_S", 0.05)
    gemini_home = tmp_path / ".gemini"
    (gemini_home / "antigravity-cli" / "log").mkdir(parents=True)
    env = {**os.environ, "GEMINI_HOME": str(gemini_home)}

    init = json.dumps(
        {
            "event": "init",
            "conversation_id": "11111111-1111-4111-8111-08c302000001",
            "model": "gemini-pro-orchestrator-neon",
        }
    )
    result = json.dumps(
        {
            "event": "result",
            "status": "ERROR",
            "error": (
                "Individual quota reached. Please upgrade your subscription to increase "
                "your limits. Resets in 2h20m12s."
            ),
        }
    )
    argv = _script_argv(
        tmp_path,
        "fake_agy_hang_after_result.py",
        f"import time\nprint({init!r}, flush=True)\n"
        f"print({result!r}, flush=True)\ntime.sleep(60)\n",
    )
    proc = await _spawn_fake(argv, env, tmp_path)
    plan = rc.CliPlan(argv, env, None, "agy", None)
    events: list[dict[str, Any]] = []
    session = _make_session(tmp_path, session_id="s-08c302")
    handle = _make_handle(session, events, turn_id="t-08c302")

    t0 = time.monotonic()
    outcome = await asyncio.wait_for(
        rc._drive_cli(
            handle,
            proc,
            plan,
            "agy-cli",
            cwd=tmp_path,
            started_at=time.time(),
            placement=None,
            tree=None,
            bridge=None,
        ),
        timeout=5.0,
    )
    assert time.monotonic() - t0 < 3.0
    assert outcome.status == "error"
    assert "Individual quota reached" in (outcome.error or "")
    assert proc.returncode is not None
    assert "s-08c302" not in rc._LINGERING

    before = time.time()
    hit = mf.detect(outcome.error, outcome.limit, model=session.model)
    assert hit is not None and hit.kind == "usage"
    assert hit.resets_at is not None
    expected = 2 * 3600 + 20 * 60 + 12
    assert expected - 30 <= hit.resets_at - before <= expected + 30


@pytest.mark.asyncio
async def test_08c302_failover_recovers_after_hung_agy_quota_result(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _patch_failover_env(monkeypatch, tmp_path, order=["antigravity", "codex"])
    monkeypatch.setattr(rc, "_RESULT_EXIT_GRACE_S", 0.05)
    gemini_home = tmp_path / ".gemini"
    (gemini_home / "antigravity-cli" / "log").mkdir(parents=True)
    env = {**os.environ, "GEMINI_HOME": str(gemini_home)}

    init = json.dumps(
        {
            "event": "init",
            "conversation_id": "11111111-1111-4111-8111-08c302000001",
            "model": "gemini-pro-orchestrator-neon",
        }
    )
    result = json.dumps(
        {
            "event": "result",
            "status": "ERROR",
            "error": (
                "Individual quota reached. Please upgrade your subscription to increase "
                "your limits. Resets in 2h20m12s."
            ),
        }
    )
    agy_argv = _script_argv(
        tmp_path,
        "fake_agy_08c302.py",
        f"import time\nprint({init!r}, flush=True)\n"
        f"print({result!r}, flush=True)\ntime.sleep(60)\n",
    )
    cx_lines = [
        json.dumps({"type": "thread.started", "thread_id": "33333333-3333-4333-8333-08c302000003"}),
        json.dumps(
            {
                "type": "item.completed",
                "item": {"id": "i1", "type": "agent_message", "text": "Recovered on Codex."},
            }
        ),
        json.dumps({"type": "turn.completed", "usage": {}}),
    ]
    codex_argv = _script_argv(
        tmp_path,
        "fake_codex_08c302.py",
        "".join(f"print({line!r}, flush=True)\n" for line in cx_lines),
    )

    def plan_agy_fake(**_kw: Any) -> rc.CliPlan:
        return rc.CliPlan(agy_argv, env, None, "agy", None)

    def plan_codex_fake(**_kw: Any) -> rc.CliPlan:
        return rc.CliPlan(codex_argv, env, None, "codex", None)

    monkeypatch.setitem(rc._PLANNERS, "agy-cli", plan_agy_fake)
    monkeypatch.setitem(rc._PLANNERS, "codex-cli", plan_codex_fake)

    events: list[dict[str, Any]] = []
    session = _make_session(tmp_path, session_id="s-08c302-fo")
    handle = _make_handle(session, events, turn_id="t-08c302-fo")
    vendor = await asyncio.wait_for(
        rc.run_cli_turn(handle, "finish task", "agy-cli"),
        timeout=6.0,
    )
    assert vendor == "33333333-3333-4333-8333-08c302000003"
    finished = next(ev["payload"] for ev in events if ev["kind"] == "turn_finished")
    assert finished["status"] == "done"
    assert any(
        ev["kind"] == "notice" and ev["payload"].get("kind") == pf.NOTICE_KIND
        for ev in events
    )


# ----------------------------------------------------- #c0416b regression


@pytest.mark.asyncio
async def test_c0416b_silent_agy_quota_hang_without_result_is_detected_and_killed(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(watch, "AGY_STALL_POLL_S", 0.05)
    monkeypatch.setattr(watch, "AGY_QUOTA_STALL_GRACE_S", 0.15)
    gemini_home = tmp_path / ".gemini"
    log_dir = gemini_home / "antigravity-cli" / "log"
    log_dir.mkdir(parents=True)
    log_name = time.strftime("cli-%Y%m%d_%H%M%S.log")
    log_file = log_dir / log_name
    env = {**os.environ, "GEMINI_HOME": str(gemini_home)}

    init = json.dumps(
        {
            "event": "init",
            "conversation_id": "22222222-2222-4222-8222-c0416b000002",
            "model": "gemini-pro-orchestrator-neon",
        }
    )
    err_line = (
        "E0101 23:07:37.754589   46686 errorreport.go:271] agent executor error: "
        "generating and executing: transport error (ResourceExhausted, HTTP 429): "
        "Individual quota reached. Please upgrade your subscription to increase your "
        "limits. Resets in 2h59m47s.: RESOURCE_EXHAUSTED (code 429): Individual quota "
        "reached. Please upgrade your subscription to increase your limits. "
        "Resets in 2h59m47s."
    )
    conv_line = (
        "I0101 21:47:53.590468 1 server.go:1563] "
        "Created conversation 22222222-2222-4222-8222-c0416b000002"
    )
    argv = _script_argv(
        tmp_path,
        "fake_agy_c0416b.py",
        (
            "import os, pathlib, time\n"
            f"p = pathlib.Path({str(log_file)!r})\n"
            "p.write_text("
            "'I0101 21:47:49.987302 35 server.go:4870] "
            "Starting language server process with pid ' "
            "+ str(os.getpid()) + '\\n'"
            f" + {conv_line!r} + '\\n'"
            f" + {err_line!r} + '\\n', encoding='utf-8')\n"
            f"print({init!r}, flush=True)\n"
            "time.sleep(60)\n"
        ),
    )
    proc = await _spawn_fake(argv, env, tmp_path)
    plan = rc.CliPlan(argv, env, None, "agy", None)
    events: list[dict[str, Any]] = []
    session = _make_session(tmp_path, session_id="s-c0416b")
    handle = _make_handle(session, events, turn_id="t-c0416b")

    before = time.time()
    outcome = await asyncio.wait_for(
        rc._drive_cli(
            handle,
            proc,
            plan,
            "agy-cli",
            cwd=tmp_path,
            started_at=before - 1.0,
            placement=None,
            tree=None,
            bridge=None,
        ),
        timeout=5.0,
    )
    assert outcome.status == "error"
    assert outcome.error == (
        "Individual quota reached. Please upgrade your subscription to increase your "
        "limits. Resets in 2h59m47s."
    )
    assert outcome.limit is not None and outcome.limit.usage_limit is True
    assert outcome.limit.resets_at is not None
    expected = 2 * 3600 + 59 * 60 + 47
    assert expected - 30 <= outcome.limit.resets_at - before <= expected + 30
    assert proc.returncode is not None


@pytest.mark.asyncio
async def test_c0416b_failover_recovers_from_silent_agy_quota_hang(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _patch_failover_env(monkeypatch, tmp_path, order=["antigravity", "codex"])
    monkeypatch.setattr(watch, "AGY_STALL_POLL_S", 0.05)
    monkeypatch.setattr(watch, "AGY_QUOTA_STALL_GRACE_S", 0.15)
    gemini_home = tmp_path / ".gemini"
    log_dir = gemini_home / "antigravity-cli" / "log"
    log_dir.mkdir(parents=True)
    log_name = time.strftime("cli-%Y%m%d_%H%M%S.log")
    log_file = log_dir / log_name
    env = {**os.environ, "GEMINI_HOME": str(gemini_home)}

    init = json.dumps(
        {
            "event": "init",
            "conversation_id": "22222222-2222-4222-8222-c0416b000002",
            "model": "gemini-pro-orchestrator-neon",
        }
    )
    err_line = (
        "E0101 23:07:37.754589   46686 errorreport.go:271] agent executor error: "
        "generating and executing: transport error (ResourceExhausted, HTTP 429): "
        "Individual quota reached. Please upgrade your subscription to increase your "
        "limits. Resets in 2h59m47s.: RESOURCE_EXHAUSTED (code 429): Individual quota "
        "reached."
    )
    conv_line = (
        "I0101 21:47:53.590468 1 server.go:1563] "
        "Created conversation 22222222-2222-4222-8222-c0416b000002"
    )
    agy_argv = _script_argv(
        tmp_path,
        "fake_agy_c0416b_fo.py",
        (
            "import os, pathlib, time\n"
            f"p = pathlib.Path({str(log_file)!r})\n"
            "p.write_text("
            "'I0101 21:47:49.987302 35 server.go:4870] "
            "Starting language server process with pid ' "
            "+ str(os.getpid()) + '\\n'"
            f" + {conv_line!r} + '\\n'"
            f" + {err_line!r} + '\\n', encoding='utf-8')\n"
            f"print({init!r}, flush=True)\n"
            "time.sleep(60)\n"
        ),
    )
    cx_lines = [
        json.dumps({"type": "thread.started", "thread_id": "44444444-4444-4444-8444-c0416b000004"}),
        json.dumps(
            {
                "type": "item.completed",
                "item": {"id": "i1", "type": "agent_message", "text": "Continued on Codex."},
            }
        ),
        json.dumps({"type": "turn.completed", "usage": {}}),
    ]
    codex_argv = _script_argv(
        tmp_path,
        "fake_codex_c0416b.py",
        "".join(f"print({line!r}, flush=True)\n" for line in cx_lines),
    )
    monkeypatch.setitem(
        rc._PLANNERS, "agy-cli", lambda **_kw: rc.CliPlan(agy_argv, env, None, "agy", None)
    )
    monkeypatch.setitem(
        rc._PLANNERS, "codex-cli", lambda **_kw: rc.CliPlan(codex_argv, env, None, "codex", None)
    )

    events: list[dict[str, Any]] = []
    session = _make_session(tmp_path, session_id="s-c0416b-fo")
    handle = _make_handle(session, events, turn_id="t-c0416b-fo")
    vendor = await asyncio.wait_for(
        rc.run_cli_turn(handle, "finish upstream sync", "agy-cli"),
        timeout=6.0,
    )
    assert vendor == "44444444-4444-4444-8444-c0416b000004"
    finished = next(ev["payload"] for ev in events if ev["kind"] == "turn_finished")
    assert finished["status"] == "done"
    assert any(
        ev["kind"] == "notice" and ev["payload"].get("kind") == pf.NOTICE_KIND
        for ev in events
    )


# ---------------------------------------------- anti-false-positive guards


def test_scanner_ignores_startup_auth_noise_and_clears_recovered_429(tmp_path: Path) -> None:
    gemini_home = tmp_path / ".gemini"
    log_dir = gemini_home / "antigravity-cli" / "log"
    log_dir.mkdir(parents=True)
    log_file = log_dir / "cli-20270101_214749.log"
    env = {"GEMINI_HOME": str(gemini_home)}

    log_file.write_text(
        "I0101 21:47:49.000000 1 server.go:4870] Starting language server process with pid 4321\n"
        "E0101 21:47:50.000000 9 errorreport.go:271] error getting token source: "
        "You are not logged into Antigravity.\n",
        encoding="utf-8",
    )
    scanner = watch._AgyLogScanner()
    now = time.time()
    assert (
        scanner.poll(pid=4321, vendor_session="", env=env, account_id="", started_at=now - 5.0)
        == ""
    )

    with log_file.open("a", encoding="utf-8") as fh:
        fh.write(
            "E0101 21:48:00.000000 9 errorreport.go:271] generating and executing: "
            "transport error (ResourceExhausted, HTTP 429): "
            "Individual quota reached. Resets in 2h10m0s.\n"
        )
    assert "Individual quota reached" in scanner.poll(
        pid=4321, vendor_session="", env=env, account_id="", started_at=now - 5.0
    )

    # A subsequent generation request means agy retried and recovered.
    with log_file.open("a", encoding="utf-8") as fh:
        fh.write(
            "I0101 21:48:05.000000 9 http_helpers.go:974] "
            "URL: https://daily-cloudcode-pa.googleapis.com/v1internal:streamGenerateContent?alt=sse\n"
        )
    assert (
        scanner.poll(pid=4321, vendor_session="", env=env, account_id="", started_at=now - 5.0)
        == ""
    )


def test_scanner_never_cross_binds_sibling_pid_and_falls_back_to_session(tmp_path: Path) -> None:
    gemini_home = tmp_path / ".gemini"
    log_dir = gemini_home / "antigravity-cli" / "log"
    log_dir.mkdir(parents=True)
    sibling = log_dir / "cli-20270101_214749.log"
    env = {"GEMINI_HOME": str(gemini_home)}

    sibling.write_text(
        "I0101 21:47:49.000000 1 server.go:4870] Starting language server process with pid 12345\n"
        "I0101 21:47:50.000000 1 printmode.go:226] Print mode: starting "
        '(promptLength=10, model="gemini-4-neon", conversationID="other-sid")\n'
        "E0101 21:47:55.000000 1 errorreport.go:271] Individual quota reached. Resets in 1h0m0s.\n",
        encoding="utf-8",
    )
    now = time.time()
    # Prefix PID 1234 must never match 12345, and unknown session must not match other-sid.
    assert (
        watch._find_agy_log(
            pid=1234,
            vendor_session="my-sid",
            env=env,
            account_id="",
            started_at=now - 5.0,
        )
        is None
    )

    own = log_dir / "cli-20990101_000000.log"
    own.write_text(
        "I0101 21:47:50.000000 1 server.go:4870] Starting language server process with pid 99999\n"
        "I0101 21:47:51.000000 1 session.go:312] "
        "Print mode: conversation=my-sid, sending message\n",
        encoding="utf-8",
    )
    matched = watch._find_agy_log(
        pid=1234,  # wrapper shim PID absent from log -> falls back to vendor_session
        vendor_session="my-sid",
        env=env,
        account_id="",
        started_at=now - 5.0,
    )
    assert matched == own


# ----------------------------------------- codex parity & bounded hurried reap


@pytest.mark.asyncio
async def test_codex_turn_failed_with_hung_process_settles_and_kills_immediately(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(rc, "_RESULT_EXIT_GRACE_S", 0.05)
    started = json.dumps({"type": "thread.started", "thread_id": "cx-hung"})
    failed = json.dumps(
        {
            "type": "turn.failed",
            "error": {
                "message": "Usage limit exceeded",
                "codex_error_info": "usage_limit_exceeded",
            },
        }
    )
    argv = _script_argv(
        tmp_path,
        "fake_codex_hang.py",
        f"import time\nprint({started!r}, flush=True)\n"
        f"print({failed!r}, flush=True)\ntime.sleep(60)\n",
    )
    env = {**os.environ, "CODEX_HOME": str(tmp_path / "codex-home")}
    proc = await _spawn_fake(argv, env, tmp_path)
    plan = rc.CliPlan(argv, env, None, "codex", None)
    events: list[dict[str, Any]] = []
    session = _make_session(
        tmp_path, session_id="s-codex-hung", provider="openai-codex", model="gpt-6.2-sol"
    )
    handle = _make_handle(session, events, turn_id="t-codex-hung")

    t0 = time.monotonic()
    outcome = await asyncio.wait_for(
        rc._drive_cli(
            handle,
            proc,
            plan,
            "codex-cli",
            cwd=tmp_path,
            started_at=time.time(),
            placement=None,
            tree=None,
            bridge=None,
        ),
        timeout=5.0,
    )
    assert time.monotonic() - t0 < 3.0
    assert outcome.status == "error"
    assert outcome.limit is not None and outcome.limit.usage_limit is True
    assert proc.returncode is not None
    assert "s-codex-hung" not in rc._LINGERING


@pytest.mark.asyncio
async def test_reap_after_answer_caps_hurried_wait_despite_noisy_stderr(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(rc, "_REAP_GRACE_S", 10.0)
    monkeypatch.setattr(rc, "_REAP_HURRY_S", 0.25)
    argv = _script_argv(
        tmp_path,
        "noisy_linger.py",
        (
            "import sys, time\n"
            "for i in range(200):\n"
            "    print(f'spam {i}', file=sys.stderr, flush=True)\n"
            "    time.sleep(0.05)\n"
        ),
    )
    proc = await _spawn_fake(argv, dict(os.environ), tmp_path)
    hurry = asyncio.Event()
    hurry.set()
    cleaned: list[bool] = []
    t0 = time.monotonic()
    await asyncio.wait_for(
        reap._reap_after_answer(
            hurry, proc, "t-hurry", "agy-cli", False, lambda: cleaned.append(True)
        ),
        timeout=3.0,
    )
    assert time.monotonic() - t0 < 2.0
    assert proc.returncode is not None
    assert cleaned == [True]
