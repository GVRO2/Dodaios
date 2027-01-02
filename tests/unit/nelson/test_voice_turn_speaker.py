"""Fail-closed per-turn speaker resolution and transport wiring (BL-010 T06/T27)."""

from __future__ import annotations

import asyncio
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import numpy as np
import pytest

from dodaios.core.config import JarvisConfig
from dodaios.live import native as native_mod
from dodaios.live import subscription as sub_mod
from dodaios.memory.vault.models import NO_PERSONAL, OWNER, Subject, for_turn, turn_subject
from dodaios.realtime import session as rt_mod
from dodaios.realtime.protocol import RealtimeSessionConfig
from dodaios.speech import speaker_runtime
from dodaios.speech.speaker_embedding import EmbeddingResult
from dodaios.speech.speaker_identity import Decision
from dodaios.speech.voice_profiles import VoiceProfileStore
from dodaios.speech.voice_turn_speaker import (
    ERASED_VOICE_NOTE,
    UtterancePcmBuffer,
    VoiceSpeakerTracker,
    resolve_realtime_speaker_memory,
)
from tests.fakes.fake_secret_store import FakeSecretStore


def _enabled_config() -> JarvisConfig:
    return JarvisConfig.model_validate(
        {"speaker": {"enabled": True, "min_similarity": 0.6, "min_margin": 0.15}}
    )


def _disabled_config() -> JarvisConfig:
    return JarvisConfig.model_validate({"speaker": {"enabled": False}})


def _vec(index: int) -> tuple[float, ...]:
    vals = [0.0] * 256
    vals[index] = 1.0
    return tuple(vals)


def _pcm16(seconds: float = 1.5, sample_rate: int = 16_000, amp: float = 0.2) -> bytes:
    samples = np.full(int(seconds * sample_rate), int(amp * 32767), dtype="<i2")
    return samples.tobytes()


class _FakeEmbedder:
    def __init__(self, result: EmbeddingResult | None = None, *, error: Exception | None = None,
                 delay_s: float = 0.0) -> None:
        self.result = result or EmbeddingResult(_vec(0))
        self.error = error
        self.delay_s = delay_s
        self.closed = False
        self.calls = 0

    def embed(self, samples, sample_rate):
        assert sample_rate == 16_000
        assert samples
        self.calls += 1
        if self.delay_s:
            time.sleep(self.delay_s)
        if self.error is not None:
            raise self.error
        return self.result

    def close(self) -> None:
        self.closed = True


def _make_store(tmp_path: Path) -> tuple[VoiceProfileStore, str, str]:
    store = VoiceProfileStore(tmp_path / "voice.sqlite3", FakeSecretStore())
    owner_id = store.enroll(
        scope=speaker_runtime.SCOPE,
        subject_ref="owner",
        model_version=speaker_runtime.MODEL_VERSION,
        consent_version="v1",
        vector=_vec(0),
        display_name="Owner",
    )
    ana_id = store.enroll(
        scope=speaker_runtime.SCOPE,
        subject_ref="subj_ana",
        model_version=speaker_runtime.MODEL_VERSION,
        consent_version="v1",
        vector=_vec(1),
        display_name="Ana",
    )
    return store, owner_id, ana_id


def test_pcm_buffer_resamples_bounds_and_clears() -> None:
    buf = UtterancePcmBuffer(max_samples=16_000)
    buf.append_pcm16(_pcm16(seconds=0.5, sample_rate=48_000), 48_000)
    samples = buf.take_samples()
    assert len(samples) == 8_000
    assert buf.take_samples() == []

    buf.append_pcm16(_pcm16(seconds=2.0, sample_rate=16_000), 16_000)
    bounded = buf.take_samples()
    assert len(bounded) == 16_000


def test_flag_off_keeps_owner_and_never_calls_embedder(tmp_path: Path) -> None:
    store, _, _ = _make_store(tmp_path)
    embedder = _FakeEmbedder()
    tracker = VoiceSpeakerTracker(
        _disabled_config(), store_factory=lambda: store, embedder_factory=lambda: embedder
    )
    assert tracker.is_active is False
    assert tracker.initial_subject() is OWNER
    assert tracker.include_owner_notebooks(NO_PERSONAL) is True
    tracker.append_pcm16(_pcm16(), 16_000)
    decision = asyncio.run(tracker.resolve_turn("hello"))
    assert decision.active is False
    assert decision.subject is OWNER
    assert embedder.calls == 0


def test_owner_and_member_matches_and_speaker_change(tmp_path: Path) -> None:
    store, _, _ = _make_store(tmp_path)
    current = {"vec": _vec(0)}
    created: list[_FakeEmbedder] = []

    def make_embedder() -> _FakeEmbedder:
        emb = _FakeEmbedder(EmbeddingResult(current["vec"]))
        created.append(emb)
        return emb

    tracker = VoiceSpeakerTracker(
        _enabled_config(), store_factory=lambda: store, embedder_factory=make_embedder
    )
    assert tracker.initial_subject() is NO_PERSONAL
    assert tracker.include_owner_notebooks(NO_PERSONAL) is False

    tracker.append_pcm16(_pcm16(), 16_000)
    first = asyncio.run(tracker.resolve_turn("what is on my calendar?"))
    assert first.subject is OWNER
    assert first.hint is not None and first.hint.decision is Decision.MATCHED
    assert first.speaker_changed is False
    assert tracker.include_owner_notebooks(first.subject) is True
    assert created[-1].closed is True

    current["vec"] = _vec(1)
    tracker.append_pcm16(_pcm16(), 16_000)
    second = asyncio.run(tracker.resolve_turn("what are my notes?"))
    assert second.subject == Subject.member("subj_ana")
    assert second.speaker_changed is True
    assert tracker.include_owner_notebooks(second.subject) is False
    assert created[-1].closed is True


def test_fail_closed_for_short_unknown_error_timeout_and_unsupported_transport(
    tmp_path: Path,
) -> None:
    store, _, _ = _make_store(tmp_path)

    # Short audio -> unknown -> NO_PERSONAL
    emb_unused = _FakeEmbedder()
    tracker = VoiceSpeakerTracker(
        _enabled_config(), store_factory=lambda: store, embedder_factory=lambda: emb_unused
    )
    tracker.append_pcm16(_pcm16(seconds=0.3), 16_000)
    short = asyncio.run(tracker.resolve_turn("hi"))
    assert short.subject is NO_PERSONAL
    assert short.hint is not None and short.hint.decision is Decision.UNKNOWN
    assert emb_unused.calls == 0

    # Unsupported transport -> unavailable -> NO_PERSONAL
    tracker.append_pcm16(_pcm16(), 16_000)
    unsup = asyncio.run(tracker.resolve_turn("hi", allow_identification=False))
    assert unsup.subject is NO_PERSONAL
    assert unsup.hint is not None and unsup.hint.decision is Decision.UNAVAILABLE

    # Embedder raises -> unavailable -> NO_PERSONAL
    tracker_err = VoiceSpeakerTracker(
        _enabled_config(),
        store_factory=lambda: store,
        embedder_factory=lambda: _FakeEmbedder(error=RuntimeError("boom")),
    )
    tracker_err.append_pcm16(_pcm16(), 16_000)
    failed = asyncio.run(tracker_err.resolve_turn("hi"))
    assert failed.subject is NO_PERSONAL
    assert failed.hint is not None and failed.hint.decision is Decision.UNAVAILABLE

    # Timeout -> unavailable -> NO_PERSONAL
    tracker_slow = VoiceSpeakerTracker(
        _enabled_config(),
        store_factory=lambda: store,
        embedder_factory=lambda: _FakeEmbedder(delay_s=0.25),
        deadline_s=0.05,
    )
    tracker_slow.append_pcm16(_pcm16(), 16_000)
    timed_out = asyncio.run(tracker_slow.resolve_turn("hi"))
    assert timed_out.subject is NO_PERSONAL
    assert timed_out.hint is not None and timed_out.hint.decision is Decision.UNAVAILABLE


def test_erase_command_revokes_only_matched_speaker(tmp_path: Path) -> None:
    store, owner_id, ana_id = _make_store(tmp_path)
    tracker = VoiceSpeakerTracker(
        _enabled_config(),
        store_factory=lambda: store,
        embedder_factory=lambda: _FakeEmbedder(EmbeddingResult(_vec(1))),
    )
    tracker.append_pcm16(_pcm16(), 16_000)
    decision = asyncio.run(tracker.resolve_turn("erase my voice"))
    assert decision.erased is True
    assert decision.subject is NO_PERSONAL
    remaining = {p.profile_id for p in store.profiles(speaker_runtime.SCOPE)}
    assert owner_id in remaining
    assert ana_id not in remaining

    # Unknown speaker saying the command erases nothing.
    unknown_tracker = VoiceSpeakerTracker(
        _enabled_config(),
        store_factory=lambda: store,
        embedder_factory=lambda: _FakeEmbedder(EmbeddingResult(_vec(9))),
    )
    unknown_tracker.append_pcm16(_pcm16(), 16_000)
    no_erase = asyncio.run(unknown_tracker.resolve_turn("erase my voice"))
    assert no_erase.erased is False
    assert owner_id in {p.profile_id for p in store.profiles(speaker_runtime.SCOPE)}


def test_native_manual_response_switches_memory_resets_connection_and_wraps_tools(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store, _, _ = _make_store(tmp_path)
    current = {"vec": _vec(0)}
    session = object.__new__(native_mod.NativeLiveVoiceSession)
    session._config = _enabled_config()
    session._closing = False
    session.owner_on_line = True
    session._language = "en"
    session._sent_memory = ""
    session._active_model = "fake"
    session._active_user_turn = None
    session._wire_epoch = 1
    session._cue_planner = SimpleNamespace(on_clear=lambda **_: None)
    session._native_config = RealtimeSessionConfig(instructions="BASE", model="fake", history=())
    session._speaker_tracker = VoiceSpeakerTracker(
        session._config,
        store_factory=lambda: store,
        embedder_factory=lambda: _FakeEmbedder(EmbeddingResult(current["vec"])),
    )
    session._turn_subject = session._speaker_tracker.initial_subject()
    sent_notices: list[dict] = []

    async def send_json(payload: dict) -> None:
        sent_notices.append(payload)

    session._send_json = send_json
    opened_cfgs = []

    class FakeConn:
        creates_responses_automatically = False

        def __init__(self) -> None:
            self.updates: list[dict] = []
            self.responses = 0
            self.closed = False

        async def update_session(self, **kwargs) -> None:
            self.updates.append(kwargs)

        async def request_response(self) -> None:
            self.responses += 1

        async def close(self) -> None:
            self.closed = True

    first_conn = FakeConn()
    session._connection = first_conn

    async def open_session(cfg):
        opened_cfgs.append(cfg)
        return FakeConn()

    session._provider = SimpleNamespace(open_session=open_session)
    seen_subjects: list[Subject] = []

    async def fake_recall(text: str) -> str:
        seen_subjects.append(turn_subject())
        if turn_subject() is OWNER:
            return "OWNER_VAULT"
        if turn_subject() == Subject.member("subj_ana"):
            return "ANA_VAULT"
        return ""

    monkeypatch.setattr(native_mod, "recall_memory", fake_recall)
    monkeypatch.setattr(native_mod, "_memory", lambda: "OWNER_NOTEBOOK")

    class FakeTools:
        revision = 1
        end_requested = False

        async def execute_releasable(self, *_args, **_kwargs):
            seen_subjects.append(turn_subject())
            return {"ok": True}

    session._tools = FakeTools()

    async def run() -> None:
        # Turn 1: owner
        session._speaker_tracker.append_pcm16(_pcm16(), 16_000)
        await session._request_native_response("en", "my plans", 1)
        assert "OWNER_NOTEBOOK" in first_conn.updates[-1]["instructions"]
        assert "OWNER_VAULT" in first_conn.updates[-1]["instructions"]
        assert first_conn.responses == 1

        # Turn 2: member -> resets connection with empty history and omits owner notebook
        current["vec"] = _vec(1)
        session._speaker_tracker.append_pcm16(_pcm16(), 16_000)
        await session._request_native_response("en", "ana plans", 1)
        assert first_conn.closed is True
        assert opened_cfgs[-1].history == ()
        assert "OWNER_NOTEBOOK" not in opened_cfgs[-1].instructions
        new_conn = session._connection
        assert "OWNER_NOTEBOOK" not in new_conn.updates[-1]["instructions"]
        assert "ANA_VAULT" in new_conn.updates[-1]["instructions"]
        assert new_conn.responses == 1

        # Tool call runs under member subject
        session._connection = new_conn
        session._connection.send_tool_result = AsyncMock()
        session._native_turn_complete = False
        await session._call(SimpleNamespace(call_id="c1", tool_name="remember", tool_args={}), 1)
        assert seen_subjects[-1] == Subject.member("subj_ana")

        # Turn 3: member erases their own voice -> emits notice & withholds memory
        session._speaker_tracker.append_pcm16(_pcm16(), 16_000)
        await session._request_native_response("en", "erase my voice", 1)
        assert {"type": "voice_profile_erased"} in sent_notices
        assert ERASED_VOICE_NOTE in session._connection.updates[-1]["instructions"]
        assert "ANA_VAULT" not in session._connection.updates[-1]["instructions"]

    asyncio.run(run())


def test_subscription_withholds_owner_memory_and_tools_when_speaker_active(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = object.__new__(sub_mod.SubscriptionLiveVoiceSession)
    session._config = JarvisConfig.model_validate(
        {
            "speaker": {"enabled": True, "min_similarity": 0.6, "min_margin": 0.15},
            "live": {"configured": True, "model": "gpt-realtime", "backend_model": "gpt-5"},
        }
    )
    session._session_identity = "STALE_WITH_OWNER_MEMORY"
    seen_include_memory: list[bool] = []
    seen_subjects: list[Subject] = []

    def fake_identity(_cfg, *, include_memory: bool = True) -> str:
        seen_include_memory.append(include_memory)
        return "NO_MEM" if not include_memory else "WITH_MEM"

    async def fake_recall(_query: str) -> str:
        seen_subjects.append(turn_subject())
        return ""

    class FakeTools:
        revision = 1

        def declarations(self, defer_catalog: bool = False):
            return []

        def steering_replay_key(self, *_args):
            return None

        def approval_effect_key(self, *_args):
            return None

        async def execute_releasable(self, *_args, **_kwargs):
            seen_subjects.append(turn_subject())
            return {"success": True}

    session._tools = FakeTools()
    session._steering_receipts = {}
    monkeypatch.setattr(sub_mod, "_identity", fake_identity)
    monkeypatch.setattr(sub_mod, "recall_memory", fake_recall)

    async def run() -> None:
        backend = await session._backend_config("secret", application_event=False)
        assert seen_include_memory == [False]
        assert "STALE_WITH_OWNER_MEMORY" not in backend["instructions"]
        assert seen_subjects == [NO_PERSONAL]
        await session._execute_steerable_call({"call_id": "1", "name": "remember"}, {}, 1)
        assert seen_subjects[-1] is NO_PERSONAL

    asyncio.run(run())


def test_realtime_session_instructions_and_speaker_switch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(rt_mod, "_learned_block", lambda compact=False: "OWNER_LEARNED")
    with_mem = rt_mod._session_instructions("en", include_memory=True)
    without_mem = rt_mod._session_instructions("en", include_memory=False)
    assert "OWNER_LEARNED" in with_mem
    assert "OWNER_LEARNED" not in without_mem

    store, _, _ = _make_store(tmp_path)
    session = object.__new__(rt_mod.RealtimeVoiceSession)
    session.session_id = "rt-1"
    session._config = _enabled_config()
    session._speaker_tracker = VoiceSpeakerTracker(
        session._config,
        store_factory=lambda: store,
        embedder_factory=lambda: _FakeEmbedder(EmbeddingResult(_vec(1))),
    )
    session._turn_subject = session._speaker_tracker.initial_subject()
    cleared = []

    async def clear_conv() -> None:
        cleared.append(True)

    session._session = SimpleNamespace(clear_conversation=clear_conv)
    session._speaker_tracker._last_subject = OWNER
    session._send_json = AsyncMock()
    seen_subjects: list[Subject] = []

    async def fake_recall(_text: str, *, compact: bool = False) -> str:
        seen_subjects.append(turn_subject())
        return "ANA_MEM" if turn_subject() == Subject.member("subj_ana") else ""

    monkeypatch.setattr(rt_mod, "_voice_memory_recall", fake_recall)

    async def run() -> None:
        session._speaker_tracker.append_pcm16(_pcm16(), 16_000)
        recalled, include_notebooks = await resolve_realtime_speaker_memory(
            session, "hello", compact=False, recall_fn=fake_recall
        )
        assert recalled == "ANA_MEM"
        assert include_notebooks is False
        assert cleared == [True]
        assert seen_subjects == [Subject.member("subj_ana")]
        with for_turn(OWNER):
            assert turn_subject() is OWNER

    asyncio.run(run())
