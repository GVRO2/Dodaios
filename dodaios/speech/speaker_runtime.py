"""Lazy local store and identity constants shared by enrollment and voice turns."""

from __future__ import annotations

from functools import lru_cache

from dodaios.core.paths import user_data_dir
from dodaios.speech.local_models import SPEAKER_MODEL_ID
from dodaios.speech.voice_profiles import VoiceProfileStore

SCOPE = "household"
MODEL_VERSION = SPEAKER_MODEL_ID


@lru_cache(maxsize=1)
def profile_store() -> VoiceProfileStore:
    from dodaios.society.credentials import OsSecrets

    folder = user_data_dir() / "nelson"
    folder.mkdir(parents=True, exist_ok=True)
    return VoiceProfileStore(folder / "voice_profiles.sqlite3", OsSecrets())
