"""Speaker recognition thresholds and the personal-use switch (BL-010 T08).

Release thresholds come from the full calibration and are not set yet. Until
then the owner can switch on household thresholds taken from their own
calibration report; they are reported as not validated.
"""

from __future__ import annotations

import json
import tomllib
from pathlib import Path

import pytest

from dodaios.core.config import JarvisConfig
from dodaios.speech import speaker_identity
from dodaios.speech.speaker_identity import Thresholds
from dodaios.speech.speaker_policy import (
    ActiveThresholds,
    active_thresholds,
    clear_personal_thresholds,
    write_personal_thresholds,
)
from scripts import voice_calibration as cal


def config(**speaker: object) -> JarvisConfig:
    return JarvisConfig.model_validate({"speaker": speaker})


def test_by_default_identification_is_off_and_has_no_thresholds() -> None:
    assert JarvisConfig().speaker.enabled is False
    assert active_thresholds(JarvisConfig()) is None


def test_personal_thresholds_count_only_when_enabled_and_both_are_set() -> None:
    on = config(enabled=True, min_similarity=0.52, min_margin=0.1)

    assert active_thresholds(on) == ActiveThresholds(Thresholds(0.52, 0.1), validated=False)
    assert active_thresholds(config(enabled=False, min_similarity=0.52, min_margin=0.1)) is None
    assert active_thresholds(config(enabled=True, min_similarity=0.52)) is None
    assert active_thresholds(config(enabled=True, min_margin=0.1)) is None


def test_release_thresholds_win_and_are_validated(monkeypatch: pytest.MonkeyPatch) -> None:
    release = Thresholds(0.6, 0.15)
    monkeypatch.setattr(speaker_identity, "RELEASE_THRESHOLDS", release)

    assert active_thresholds(JarvisConfig()) is None
    personal = config(enabled=True, min_similarity=0.4, min_margin=0.05)
    assert active_thresholds(personal) == ActiveThresholds(release, validated=True)


@pytest.mark.parametrize(
    "values", [{"min_similarity": 1.5}, {"min_similarity": 0.0}, {"min_margin": 2.5}]
)
def test_out_of_range_thresholds_are_refused_when_the_config_loads(values: dict) -> None:
    with pytest.raises(ValueError):
        config(enabled=True, **{"min_similarity": 0.5, "min_margin": 0.1, **values})


def test_writing_personal_thresholds_switches_the_feature_on_atomically(tmp_path: Path) -> None:
    path = tmp_path / "jarvis.toml"
    path.write_text('[tts]\nvolume = 0.5\n', encoding="utf-8")

    write_personal_thresholds(Thresholds(0.52, 0.1), path=path)

    written = tomllib.loads(path.read_text(encoding="utf-8"))
    assert written["speaker"] == {"enabled": True, "min_similarity": 0.52, "min_margin": 0.1}
    assert written["tts"] == {"volume": 0.5}

    clear_personal_thresholds(path=path)
    cleared = tomllib.loads(path.read_text(encoding="utf-8"))["speaker"]
    assert cleared["enabled"] is False


def report(verdict: str, thresholds: dict | None) -> dict:
    return {"schema": 1, "verdict": verdict, "speakers": 2, "thresholds": thresholds}


def run_apply(tmp_path: Path, data: dict, *flags: str) -> tuple[int, Path]:
    source = tmp_path / "calibration-report.json"
    source.write_text(json.dumps(data), encoding="utf-8")
    target = tmp_path / "jarvis.toml"
    code = cal.main(["apply-personal", "--report", str(source), "--config", str(target), *flags])
    return code, target


GOOD = {"min_similarity": 0.52, "min_margin": 0.1}


@pytest.mark.parametrize("verdict", ["TARGET_MET_COVERAGE_UNMET", "PASS"])
def test_apply_personal_writes_thresholds_from_a_report_that_met_the_targets(
    tmp_path: Path, verdict: str
) -> None:
    code, target = run_apply(tmp_path, report(verdict, GOOD), "--accept-unvalidated")

    assert code == 0
    assert tomllib.loads(target.read_text(encoding="utf-8"))["speaker"]["min_similarity"] == 0.52


def test_apply_personal_needs_the_unvalidated_notice_accepted(tmp_path: Path, capsys) -> None:
    code, target = run_apply(tmp_path, report("PASS", GOOD))

    assert code == 2 and not target.exists()
    assert "not validated" in capsys.readouterr().err


@pytest.mark.parametrize(
    "data",
    [
        report("FAIL", GOOD),
        report("PASS", None),
        {**report("PASS", GOOD), "speakers": 1},
    ],
    ids=["targets-missed", "no-thresholds", "a-single-speaker"],
)
def test_apply_personal_refuses_a_report_that_does_not_support_it(
    tmp_path: Path, data: dict
) -> None:
    code, target = run_apply(tmp_path, data, "--accept-unvalidated")

    assert code == 3 and not target.exists()
