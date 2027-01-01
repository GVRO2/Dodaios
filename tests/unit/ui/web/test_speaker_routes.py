"""Owner enrollment API keeps audio transient and commits only on confirmation."""

from __future__ import annotations

import io
import wave
from pathlib import Path

import numpy as np
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from dodaios.core.config import JarvisConfig
from dodaios.speech import speaker_runtime
from dodaios.speech.speaker_embedding import EmbeddingResult
from dodaios.speech.voice_profiles import VoiceProfileStore
from dodaios.ui.web import speaker_routes
from dodaios.ui.web.control_auth import require_control_key_or_session, require_local_admin
from tests.fakes.fake_secret_store import FakeSecretStore


class FakeEmbedder:
    def embed(self, samples, sample_rate):
        assert sample_rate == 16_000
        assert samples
        return EmbeddingResult((1.0,) + (0.0,) * 255)


def wav(level: float = 0.2, *, seconds: int = 2) -> bytes:
    data = np.full(seconds * 16_000, int(level * 32767), dtype="<i2")
    out = io.BytesIO()
    with wave.open(out, "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(16_000)
        file.writeframes(data.tobytes())
    return out.getvalue()


@pytest.fixture
def setup(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    app = FastAPI()
    app.include_router(speaker_routes.router)
    app.dependency_overrides[require_control_key_or_session] = lambda: None
    app.dependency_overrides[require_local_admin] = lambda: None
    store = VoiceProfileStore(tmp_path / "voice.sqlite3", FakeSecretStore())
    monkeypatch.setattr(speaker_runtime, "profile_store", lambda: store)
    monkeypatch.setattr(speaker_routes, "_SingleUseEmbedder", FakeEmbedder)
    monkeypatch.setattr(
        speaker_routes, "load_config", lambda: JarvisConfig.model_validate(
            {"speaker": {"enabled": True, "min_similarity": 0.5, "min_margin": 0.1}}
        ),
    )
    speaker_routes._drafts.clear()
    with TestClient(app, headers={"sec-fetch-site": "same-origin"}) as client:
        yield client, store
    speaker_routes._drafts.clear()


def test_enrollment_requires_consent_and_calibration(setup, monkeypatch) -> None:
    client, store = setup
    refused = client.post("/api/speaker/enroll", json={"name": "Ana", "consent": False})
    assert refused.status_code == 403
    monkeypatch.setattr(speaker_routes, "active_thresholds", lambda _: None)
    response = client.post("/api/speaker/enroll", json={"name": "Ana", "consent": True})
    assert response.status_code == 409
    assert store.profiles(speaker_runtime.SCOPE) == []


def test_three_distinct_samples_confirm_a_named_profile_and_revoke_only_it(setup) -> None:
    client, store = setup
    begin = client.post("/api/speaker/enroll", json={"name": "Ana", "consent": True})
    assert begin.status_code == 200
    token = begin.json()["session_id"]
    assert begin.json()["prompts"] == ["day", "place", "plan"]
    assert store.profiles(speaker_runtime.SCOPE) == []
    for count, prompt in enumerate(begin.json()["prompts"], start=1):
        sample = client.post(
            f"/api/speaker/enroll/{token}/samples/{prompt}",
            content=wav(), headers={"content-type": "audio/wav"},
        )
        assert sample.json() == {
            "accepted": True, "issue": None, "recordings": count, "ready": count == 3,
        }
        assert store.profiles(speaker_runtime.SCOPE) == []
    saved = client.post(f"/api/speaker/enroll/{token}/confirm")
    assert saved.status_code == 200
    profile = saved.json()
    assert profile["name"] == "Ana" and profile["subject_ref"].startswith("subj_")
    status = client.get("/api/speaker").json()
    assert status["turns_connected"] is False
    assert status["profiles"][0]["name"] == "Ana"
    (template,) = store.templates(speaker_runtime.SCOPE, speaker_runtime.MODEL_VERSION)
    assert template.profile_id == profile["id"]
    assert client.delete(f"/api/speaker/profiles/{profile['id']}").json() == {"revoked": True}
    assert client.delete(f"/api/speaker/profiles/{profile['id']}").json() == {"revoked": False}
    assert store.profiles(speaker_runtime.SCOPE) == []


def test_poor_or_repeated_sample_is_refused_and_cancel_keeps_nothing(setup) -> None:
    client, store = setup
    token = client.post(
        "/api/speaker/enroll", json={"name": "Owner", "owner": True, "consent": True},
    ).json()["session_id"]
    path = f"/api/speaker/enroll/{token}/samples/day"
    too_quiet = client.post(path, content=wav(0.0), headers={"content-type": "audio/wav"})
    assert too_quiet.json()["issue"] == "too_quiet"
    accepted = client.post(path, content=wav(), headers={"content-type": "audio/wav"})
    assert accepted.json()["recordings"] == 1
    repeated = client.post(path, content=wav(), headers={"content-type": "audio/wav"})
    assert repeated.json()["issue"] == "same_phrase"
    assert client.post(f"/api/speaker/enroll/{token}/confirm").status_code == 422
    assert client.delete(f"/api/speaker/enroll/{token}").json() == {"cancelled": True}
    assert client.post(f"/api/speaker/enroll/{token}/confirm").status_code == 404
    assert store.profiles(speaker_runtime.SCOPE) == []


def test_non_window_request_cannot_create_a_profile(setup) -> None:
    client, _ = setup
    client.headers.clear()
    client.cookies.clear()
    client.headers["sec-fetch-site"] = "cross-site"
    response = client.post(
        "/api/speaker/enroll", json={"name": "Ana", "consent": True},
    )
    assert response.status_code == 403
