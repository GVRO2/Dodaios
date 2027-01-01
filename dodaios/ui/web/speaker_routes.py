"""Owner-controlled speaker enrollment; raw audio exists only during one request."""

from __future__ import annotations

import asyncio
import io
import threading
import time
import uuid
import wave
from collections.abc import Sequence
from dataclasses import dataclass, field

import numpy as np
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from dodaios.core import control_key
from dodaios.core.config import load_config
from dodaios.speech import speaker_runtime
from dodaios.speech.speaker_embedding import EmbeddingResult, SpeakerEmbedder
from dodaios.speech.speaker_identity import EnrollmentSession
from dodaios.speech.speaker_policy import active_thresholds
from dodaios.speech.voice_profiles import ProfileConflict
from dodaios.ui.web.control_auth import (
    person_at_window,
    require_control_key_or_session,
    require_local_admin,
)


def _require_owner(request: Request) -> None:
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    if person_at_window(request) or (
        scheme.lower() == "bearer" and control_key.verify_control_key(token.strip())
    ):
        return
    raise HTTPException(status_code=403, detail="an owner session is required")

router = APIRouter(
    prefix="/api/speaker", tags=["speaker"],
    dependencies=[
        Depends(require_control_key_or_session),
        Depends(require_local_admin),
        Depends(_require_owner),
    ],
)

_MAX_WAV_BYTES = 600_000
_DRAFT_SECONDS = 600
_MAX_DRAFTS = 4
_PROMPTS = ("day", "place", "plan")


class BeginBody(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    owner: bool = False
    consent: bool


@dataclass(slots=True)
class Draft:
    session: EnrollmentSession
    name: str
    subject_ref: str
    created: float = field(default_factory=time.monotonic)
    lock: threading.Lock = field(default_factory=threading.Lock)
    closed: bool = False


_drafts: dict[str, Draft] = {}
_drafts_lock = threading.Lock()


class _SingleUseEmbedder:
    def embed(self, samples: Sequence[float], sample_rate: int) -> EmbeddingResult:
        engine = SpeakerEmbedder(deadline_s=10.0)
        try:
            return engine.embed(samples, sample_rate)
        finally:
            engine.close()


def _prune() -> None:
    now = time.monotonic()
    with _drafts_lock:
        expired = [key for key, row in _drafts.items() if now - row.created >= _DRAFT_SECONDS]
        removed = [_drafts.pop(key) for key in expired]
    for row in removed:
        with row.lock:
            row.closed = True
            row.session.cancel()


def _draft(token: str) -> Draft:
    _prune()
    with _drafts_lock:
        row = _drafts.get(token)
    if row is None:
        raise HTTPException(status_code=404, detail="enrollment session expired or cancelled")
    return row


def _wav_samples(data: bytes) -> list[float]:
    try:
        with wave.open(io.BytesIO(data), "rb") as source:
            if source.getnchannels() != 1 or source.getsampwidth() != 2:
                raise ValueError("recording must be mono 16-bit WAV")
            rate = source.getframerate()
            if rate != 16_000 or source.getnframes() > 15 * rate:
                raise ValueError("recording must be 16 kHz and at most 15 seconds")
            pcm = source.readframes(source.getnframes())
    except (EOFError, wave.Error) as exc:
        raise ValueError("recording is not a valid WAV file") from exc
    return (np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768.0).tolist()


@router.get("")
def status(response: Response) -> dict:
    response.headers["Cache-Control"] = "no-store"
    policy = active_thresholds(load_config())
    profiles = speaker_runtime.profile_store().profiles(speaker_runtime.SCOPE)
    return {
        "enabled": policy is not None,
        "validated": policy.validated if policy is not None else False,
        "turns_connected": False,
        "profiles": [
            {"id": p.profile_id, "subject_ref": p.subject_ref, "name": p.display_name,
             "created_ms": p.created_ms}
            for p in profiles
        ],
    }


@router.post("/enroll")
def begin(body: BeginBody, response: Response) -> dict:
    response.headers["Cache-Control"] = "no-store"
    policy = active_thresholds(load_config())
    if policy is None:
        raise HTTPException(status_code=409, detail="speaker recognition is off or uncalibrated")
    if not body.consent:
        raise HTTPException(status_code=403, detail="the speaker must agree to enrollment")
    name = body.name.strip()
    if not name:
        raise HTTPException(status_code=422, detail="name is required")
    _prune()
    with _drafts_lock:
        if len(_drafts) >= _MAX_DRAFTS:
            raise HTTPException(status_code=429, detail="too many enrollment sessions")
        token = uuid.uuid4().hex
        subject_ref = "owner" if body.owner else f"subj_{uuid.uuid4().hex}"
        _drafts[token] = Draft(
            EnrollmentSession(
                consent=True, embedder=_SingleUseEmbedder(), policy=policy.thresholds,
            ),
            name, subject_ref,
        )
    return {"session_id": token, "prompts": list(_PROMPTS), "expires_in_seconds": _DRAFT_SECONDS}


@router.post("/enroll/{token}/samples/{phrase_id}")
async def sample(token: str, phrase_id: str, request: Request, response: Response) -> dict:
    response.headers["Cache-Control"] = "no-store"
    if phrase_id not in _PROMPTS:
        raise HTTPException(status_code=422, detail="unknown phrase")
    if request.headers.get("content-type", "").split(";", 1)[0] not in {"audio/wav", "audio/x-wav"}:
        raise HTTPException(status_code=415, detail="WAV audio required")
    try:
        declared = int(request.headers.get("content-length", "0"))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="invalid content length") from exc
    if declared > _MAX_WAV_BYTES:
        raise HTTPException(status_code=413, detail="recording too large")
    data = bytearray()
    async for part in request.stream():
        data.extend(part)
        if len(data) > _MAX_WAV_BYTES:
            raise HTTPException(status_code=413, detail="recording too large")
    row = _draft(token)
    return await asyncio.to_thread(_add_sample, row, phrase_id, bytes(data))


def _add_sample(row: Draft, phrase_id: str, data: bytes) -> dict:
    try:
        samples = _wav_samples(data)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    with row.lock:
        if row.closed:
            raise HTTPException(status_code=404, detail="enrollment session expired or cancelled")
        issue = row.session.add(phrase_id, samples, 16_000)
        return {
            "accepted": issue is None, "issue": issue.value if issue is not None else None,
            "recordings": row.session.recordings, "ready": row.session.ready,
        }


@router.post("/enroll/{token}/confirm")
def confirm(token: str, response: Response) -> dict:
    response.headers["Cache-Control"] = "no-store"
    row = _draft(token)
    with row.lock:
        if row.closed:
            raise HTTPException(status_code=404, detail="enrollment session expired or cancelled")
        if active_thresholds(load_config()) is None:
            raise HTTPException(
                status_code=409, detail="speaker recognition is off or uncalibrated",
            )
        try:
            result = row.session.confirm(
                speaker_runtime.profile_store(), scope=speaker_runtime.SCOPE,
                subject_ref=row.subject_ref, model_version=speaker_runtime.MODEL_VERSION,
                consent_version="voice-enrollment-v1", display_name=row.name,
            )
        except ProfileConflict as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        row.closed = True
    with _drafts_lock:
        _drafts.pop(token, None)
    return {"id": result.profile_id, "subject_ref": row.subject_ref,
            "name": row.name, "too_close": list(result.too_close)}


@router.delete("/enroll/{token}")
def cancel(token: str, response: Response) -> dict:
    response.headers["Cache-Control"] = "no-store"
    row = _draft(token)
    with row.lock:
        row.closed = True
        row.session.cancel()
    with _drafts_lock:
        _drafts.pop(token, None)
    return {"cancelled": True}


@router.delete("/profiles/{profile_id}")
def revoke(profile_id: str, response: Response) -> dict:
    response.headers["Cache-Control"] = "no-store"
    if len(profile_id) != 32 or any(c not in "0123456789abcdef" for c in profile_id):
        raise HTTPException(status_code=422, detail="invalid profile id")
    removed = speaker_runtime.profile_store().revoke(speaker_runtime.SCOPE, profile_id)
    return {"revoked": removed}
