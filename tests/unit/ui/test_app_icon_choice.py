"""Which icon the running app shows (``dodaios/ui/app_icon.py``)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from PIL import Image

from dodaios.core import config as config_module
from dodaios.desktop_shell.icon_utils import project_icon_path
from dodaios.ui import app_icon

PET_ID = "u0123456789abcdef"


@pytest.fixture()
def env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    data = tmp_path / "data"
    folder = data / "pets" / PET_ID
    folder.mkdir(parents=True)
    Image.new("RGB", (64, 64), (90, 60, 30)).save(folder / "poster.png")
    (folder / "clip-0.mp4").write_bytes(b"\x00\x00\x00\x18ftypisom" + b"\x00" * 32)
    (folder / "pet.json").write_text(json.dumps({
        "format": "jarvis-motion/1", "id": PET_ID, "name": "Me", "description": "",
        "poster": "poster.png", "motions": {"idle": {"file": "clip-0.mp4", "loop": True}},
    }), encoding="utf-8")
    monkeypatch.setattr(config_module, "DATA_DIR", data)
    toml = tmp_path / "jarvis.toml"
    monkeypatch.setenv("JARVIS_CONFIG", str(toml))
    monkeypatch.delenv("JARVIS_INSTANCE", raising=False)
    app_icon._ui_cache.clear()
    return toml


def test_the_product_icon_while_the_setting_is_off(env: Path) -> None:
    env.write_text(f'[ui]\npet_id = "{PET_ID}"\n', encoding="utf-8")
    assert app_icon.window_icon_path() == project_icon_path()


def test_the_pet_face_when_the_setting_is_on(env: Path) -> None:
    # A BOM, as some editors save it, must not hide the setting.
    env.write_text(f'﻿[ui]\npet_id = "{PET_ID}"\npet_app_icon = true\n', encoding="utf-8")
    ico = app_icon.window_icon_path()
    assert ico.parent.name == "app-icon" and ico.name.startswith(PET_ID)
    assert app_icon.window_icon_png().suffix == ".png"


def test_explicit_values_win_over_the_file(env: Path) -> None:
    env.write_text("[ui]\npet_app_icon = false\n", encoding="utf-8")
    assert app_icon.window_icon_path(enabled=True, pet_id=PET_ID).name.startswith(PET_ID)


def test_a_dev_instance_keeps_its_own_icon(env: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    env.write_text(f'[ui]\npet_id = "{PET_ID}"\npet_app_icon = true\n', encoding="utf-8")
    monkeypatch.setenv("JARVIS_INSTANCE", "dev")
    assert app_icon.window_icon_path() == project_icon_path()


def test_refresh_tells_every_listener_and_survives_a_broken_one(
    env: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(app_icon.sys, "platform", "linux")  # no real windows touched
    heard: list[str] = []

    def broken() -> None:
        raise RuntimeError("tray gone")

    remove_broken = app_icon.add_app_icon_listener(broken)
    remove_ok = app_icon.add_app_icon_listener(lambda: heard.append("tray"))
    try:
        assert app_icon.refresh_app_icon(enabled=False) == project_icon_path()
        assert heard == ["tray"]
    finally:
        remove_broken()
        remove_ok()
    app_icon.refresh_app_icon(enabled=False)
    assert heard == ["tray"]  # removed listeners are not called again
