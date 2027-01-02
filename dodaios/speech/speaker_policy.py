"""Which thresholds speaker recognition runs with (BL-010 T08).

The release thresholds come from the full calibration over every supported
language and are not set yet. Until they are, the owner may switch on
thresholds taken from their own household's calibration report. Those are
reported as not validated, and identification stays off without them.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from dodaios.core.config import JarvisConfig
from dodaios.core.config_writer import DEFAULT_CONFIG_FILE, patch_table
from dodaios.speech import speaker_identity
from dodaios.speech.speaker_identity import Thresholds

__all__ = [
    "ActiveThresholds",
    "active_thresholds",
    "clear_personal_thresholds",
    "write_personal_thresholds",
]


@dataclass(frozen=True, slots=True)
class ActiveThresholds:
    thresholds: Thresholds
    #: True for the release calibration; False for the owner's household thresholds.
    validated: bool


def active_thresholds(config: JarvisConfig | object) -> ActiveThresholds | None:
    """The thresholds identification runs with, or ``None`` while it is off."""
    speaker = getattr(config, "speaker", None)
    if speaker is None or not getattr(speaker, "enabled", False):
        return None
    release = speaker_identity.RELEASE_THRESHOLDS
    if release is not None:
        return ActiveThresholds(release, validated=True)
    if speaker.min_similarity is not None and speaker.min_margin is not None:
        return ActiveThresholds(Thresholds(speaker.min_similarity, speaker.min_margin), False)
    return None


def write_personal_thresholds(
    thresholds: Thresholds, *, path: Path = DEFAULT_CONFIG_FILE
) -> None:
    """Switch identification on with household thresholds, in one atomic write."""
    patch_table(
        path, "speaker", "enabled", True,
        extra={"min_similarity": thresholds.min_similarity, "min_margin": thresholds.min_margin},
    )


def clear_personal_thresholds(*, path: Path = DEFAULT_CONFIG_FILE) -> None:
    """Switch identification off. Enrolled voices stay; matching just stops."""
    patch_table(path, "speaker", "enabled", False)
