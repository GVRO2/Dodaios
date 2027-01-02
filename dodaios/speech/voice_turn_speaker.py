"""Per-turn speaker resolution for live and desktop voice sessions (BL-010 T06/T27).

Raw utterance audio lives only in a bounded in-RAM ring buffer and is cleared
the moment a turn resolves. The speaker embedder is constructed lazily per
identification request and closed immediately afterwards, so nothing runs on
the boot critical path and no engine instance is shared across callers.

Fail-closed contract: while speaker recognition is enabled, every session
starts with ``NO_PERSONAL`` (no owner notebooks, no vault recall). A turn
switches to ``OWNER`` or a member only after a fresh ``MATCHED`` decision
within the deadline. Any unknown, ambiguous, short, unavailable, timed-out,
or unsupported transport turn resolves to ``NO_PERSONAL``.
"""

from __future__ import annotations

import asyncio
import logging
import threading
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Protocol

import numpy as np

from dodaios.core.config import JarvisConfig
from dodaios.memory.vault.models import NO_PERSONAL, OWNER, Subject
from dodaios.speech import speaker_runtime
from dodaios.speech.speaker_embedding import EmbeddingResult, SpeakerEmbedder
from dodaios.speech.speaker_identity import (
    MIN_SECONDS,
    Decision,
    SpeakerHint,
    SpeakerScorer,
    subject_for_hint,
)
from dodaios.speech.speaker_policy import active_thresholds
from dodaios.speech.voice_erase import handle_erase_command
from dodaios.speech.voice_profiles import VoiceProfileStore

log = logging.getLogger("dodaios.speech.voice_turn_speaker")

TARGET_SAMPLE_RATE = 16_000
MAX_BUFFER_SECONDS = 15.0
MAX_BUFFER_SAMPLES = int(TARGET_SAMPLE_RATE * MAX_BUFFER_SECONDS)
DEFAULT_DEADLINE_S = 1.0

ERASED_VOICE_NOTE = (
    "The speaker's voice profile was just removed and personal memory is "
    "unavailable for this turn. Briefly confirm that the voice profile was erased."
)


class _TurnEmbedder(Protocol):
    def embed(self, samples: Sequence[float], sample_rate: int) -> EmbeddingResult: ...

    def close(self) -> None: ...


class UtterancePcmBuffer:
    """Bounded mono float32 PCM ring buffer at 16 kHz, kept only in RAM."""

    def __init__(self, max_samples: int = MAX_BUFFER_SAMPLES) -> None:
        self._max_samples = max(1, int(max_samples))
        self._chunks: list[np.ndarray] = []
        self._length = 0
        self._lock = threading.Lock()

    def append_pcm16(self, pcm: bytes, sample_rate: int) -> None:
        if not pcm or sample_rate <= 0:
            return
        usable = len(pcm) - (len(pcm) % 2)
        if usable <= 0:
            return
        samples = np.frombuffer(pcm[:usable], dtype="<i2").astype(np.float32) / 32768.0
        if sample_rate != TARGET_SAMPLE_RATE:
            target_len = max(1, int(round(samples.size * TARGET_SAMPLE_RATE / sample_rate)))
            src_pos = np.linspace(0.0, float(samples.size - 1), num=samples.size)
            dst_pos = np.linspace(0.0, float(samples.size - 1), num=target_len)
            samples = np.interp(dst_pos, src_pos, samples).astype(np.float32)
        with self._lock:
            if samples.size >= self._max_samples:
                self._chunks = [samples[-self._max_samples :].copy()]
                self._length = self._max_samples
                return
            self._chunks.append(samples)
            self._length += int(samples.size)
            while self._length > self._max_samples and self._chunks:
                overflow = self._length - self._max_samples
                head = self._chunks[0]
                if head.size <= overflow:
                    self._length -= int(head.size)
                    self._chunks.pop(0)
                else:
                    self._chunks[0] = head[overflow:]
                    self._length -= overflow

    def take_samples(self) -> list[float]:
        with self._lock:
            if not self._chunks:
                return []
            merged = (
                self._chunks[0]
                if len(self._chunks) == 1
                else np.concatenate(self._chunks)
            )
            self._chunks.clear()
            self._length = 0
        return merged.tolist()

    def clear(self) -> None:
        with self._lock:
            self._chunks.clear()
            self._length = 0


@dataclass(frozen=True, slots=True)
class VoiceTurnDecision:
    active: bool
    hint: SpeakerHint | None
    subject: Subject
    erased: bool
    speaker_changed: bool


def _default_embedder() -> SpeakerEmbedder:
    return SpeakerEmbedder(deadline_s=DEFAULT_DEADLINE_S)


class VoiceSpeakerTracker:
    """Tracks utterance audio and resolves one turn's speaker subject safely."""

    def __init__(
        self,
        config: JarvisConfig,
        *,
        store_factory: Callable[[], VoiceProfileStore] = speaker_runtime.profile_store,
        embedder_factory: Callable[[], _TurnEmbedder] = _default_embedder,
        scope: str = speaker_runtime.SCOPE,
        model_version: str = speaker_runtime.MODEL_VERSION,
        deadline_s: float = DEFAULT_DEADLINE_S,
    ) -> None:
        self._config = config
        self._store_factory = store_factory
        self._embedder_factory = embedder_factory
        self._scope = scope
        self._model_version = model_version
        self._deadline_s = float(deadline_s)
        self._buffer = UtterancePcmBuffer()
        self._last_subject: Subject | None = None

    @property
    def is_active(self) -> bool:
        return active_thresholds(self._config) is not None

    def initial_subject(self) -> Subject:
        return NO_PERSONAL if self.is_active else OWNER

    def include_owner_notebooks(self, subject: Subject) -> bool:
        return (not self.is_active) or (subject is OWNER)

    def append_pcm16(self, pcm: bytes, sample_rate: int) -> None:
        if not self.is_active:
            return
        self._buffer.append_pcm16(pcm, sample_rate)

    def clear_audio(self) -> None:
        self._buffer.clear()

    def _finish_decision(
        self, hint: SpeakerHint, subject: Subject, *, erased: bool = False
    ) -> VoiceTurnDecision:
        changed = self._last_subject is not None and subject != self._last_subject
        self._last_subject = subject
        return VoiceTurnDecision(
            active=True,
            hint=hint,
            subject=subject,
            erased=erased,
            speaker_changed=changed,
        )

    def fail_closed_turn(self) -> VoiceTurnDecision:
        self._buffer.clear()
        return self._finish_decision(SpeakerHint(Decision.UNAVAILABLE), NO_PERSONAL)

    def _identify_and_maybe_erase(
        self, transcript: str, samples: list[float]
    ) -> tuple[SpeakerHint, bool]:
        policy = active_thresholds(self._config)
        if policy is None:
            return SpeakerHint(Decision.UNAVAILABLE), False
        if len(samples) < int(MIN_SECONDS * TARGET_SAMPLE_RATE):
            return SpeakerHint(Decision.UNKNOWN), False
        store = self._store_factory()
        templates = store.templates(self._scope, self._model_version)
        if not templates:
            return SpeakerHint(Decision.UNKNOWN), False
        embedder = self._embedder_factory()
        try:
            embedding = embedder.embed(samples, TARGET_SAMPLE_RATE)
        finally:
            embedder.close()
        hint = SpeakerScorer(templates, policy.thresholds).identify(embedding)
        outcome = handle_erase_command(transcript, hint, store, self._scope)
        return hint, outcome.erased

    async def resolve_turn(
        self, transcript: str, *, allow_identification: bool = True
    ) -> VoiceTurnDecision:
        if not self.is_active:
            return VoiceTurnDecision(
                active=False,
                hint=None,
                subject=OWNER,
                erased=False,
                speaker_changed=False,
            )
        samples = self._buffer.take_samples()
        if not allow_identification:
            return self._finish_decision(SpeakerHint(Decision.UNAVAILABLE), NO_PERSONAL)
        try:
            hint, erased = await asyncio.wait_for(
                asyncio.to_thread(self._identify_and_maybe_erase, transcript, samples),
                timeout=self._deadline_s,
            )
        except TimeoutError:
            log.warning("voice speaker identification exceeded %.2fs; withholding memory",
                        self._deadline_s)
            return self._finish_decision(SpeakerHint(Decision.UNAVAILABLE), NO_PERSONAL)
        except Exception:  # noqa: BLE001 — fail closed so memory never leaks on scorer errors
            log.warning("voice speaker identification failed; withholding memory", exc_info=True)
            return self._finish_decision(SpeakerHint(Decision.UNAVAILABLE), NO_PERSONAL)
        if erased:
            return self._finish_decision(hint, NO_PERSONAL, erased=True)
        return self._finish_decision(hint, subject_for_hint(hint, device=OWNER))


__all__ = [
    "DEFAULT_DEADLINE_S",
    "ERASED_VOICE_NOTE",
    "MAX_BUFFER_SAMPLES",
    "MAX_BUFFER_SECONDS",
    "TARGET_SAMPLE_RATE",
    "UtterancePcmBuffer",
    "VoiceSpeakerTracker",
    "VoiceTurnDecision",
]
