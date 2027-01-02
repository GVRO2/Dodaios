"""Speaker recognition configuration (BL-010)."""

from __future__ import annotations

from pydantic import BaseModel, Field


class SpeakerConfig(BaseModel):
    """Speaker recognition (BL-010): which household member is talking.

    Off by default. The thresholds are empty until a calibration report is
    applied (``scripts/voice_calibration.py apply-personal``); they come from
    the owner's own household, so the settings call them not validated.
    """

    enabled: bool = False
    min_similarity: float | None = Field(default=None, gt=0, le=1)
    min_margin: float | None = Field(default=None, gt=0, le=2)
