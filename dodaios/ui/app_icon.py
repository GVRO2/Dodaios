"""Which icon the running app shows, and putting a new one on it live.

The product icon (``project_icon_path``) stays on everything the installer
owns: the Start-Menu and desktop shortcuts, the branded launcher, the
``.desktop`` entry. The *running* app's own surfaces (the taskbar or Dock
button, the title bars, the tray) show :func:`window_icon_path`, which is the
active pet's face when ``[ui] pet_app_icon`` is on (docs/pets.md, "The app
icon") and the product icon otherwise.

A dev or other secondary instance keeps its own icon: that icon is how the
person tells the two apps apart, and the setting belongs to the default app.

:func:`refresh_app_icon` re-applies the choice to the open windows when the
setting or the pet changes. Windows switches the taskbar button at once
(per-window relaunch icon); macOS switches the Dock icon; on Linux the window
manager reads the icon when a window is created, so the title bar follows at
the next start while the tray follows at once.
"""

from __future__ import annotations

import os
import sys
import threading
import tomllib
from collections.abc import Callable
from pathlib import Path

from loguru import logger

_listeners: list[Callable[[], None]] = []
_listeners_lock = threading.Lock()
#: ``(path, mtime_ns)`` -> ``[ui]``: the tray asks on every state change.
_ui_cache: dict[tuple[str, int], dict] = {}


def _ui_table() -> dict:
    """``[ui]`` of the config this process loaded; empty when it cannot be read."""
    from dodaios.core.config import resolve_config_path  # noqa: PLC0415

    path = resolve_config_path()
    try:
        key = (str(path), path.stat().st_mtime_ns)
        if key not in _ui_cache:
            with open(path, encoding="utf-8-sig") as fh:
                table = tomllib.loads(fh.read()).get("ui", {})
            _ui_cache.clear()
            _ui_cache[key] = table if isinstance(table, dict) else {}
        return _ui_cache[key]
    except (OSError, tomllib.TOMLDecodeError) as exc:
        logger.debug("[ui] not readable for the app icon: {}", exc)
        return {}


def _pet_icon_files(enabled: bool | None, pet_id: str | None):  # noqa: ANN202 - PetAppIcon | None
    """The pet's icon files when the setting is on here, else ``None``."""
    from dodaios.core.instance import current_instance  # noqa: PLC0415

    if not current_instance().owns_ambient_duties:
        return None
    if enabled is None or pet_id is None:
        ui = _ui_table()
        enabled = bool(ui.get("pet_app_icon", False)) if enabled is None else enabled
        pet_id = str(ui.get("pet_id", "")) if pet_id is None else pet_id
    if not enabled:
        return None
    from dodaios.core.config import normalize_pet_id  # noqa: PLC0415
    from dodaios.core.pet_defaults import DEFAULT_PET_ID  # noqa: PLC0415
    from dodaios.ui.pets.app_icon import pet_app_icon  # noqa: PLC0415

    chosen = normalize_pet_id(pet_id) or DEFAULT_PET_ID
    return pet_app_icon(chosen) or pet_app_icon(DEFAULT_PET_ID)


def window_icon_path(*, enabled: bool | None = None, pet_id: str | None = None) -> Path:
    """The ``.ico`` the running app's windows and tray show."""
    from dodaios.desktop_shell.icon_utils import project_icon_path  # noqa: PLC0415

    icon = _pet_icon_files(enabled, pet_id)
    return icon.ico if icon is not None else project_icon_path()


def window_icon_png(*, enabled: bool | None = None, pet_id: str | None = None) -> Path | None:
    """The PNG counterpart of :func:`window_icon_path` (Linux and macOS)."""
    icon = _pet_icon_files(enabled, pet_id)
    if icon is not None:
        return icon.png
    from dodaios.assets import bundled_app_icon_png  # noqa: PLC0415

    return bundled_app_icon_png()


def add_app_icon_listener(callback: Callable[[], None]) -> Callable[[], None]:
    """Call ``callback`` after every :func:`refresh_app_icon`; returns the remover."""
    with _listeners_lock:
        _listeners.append(callback)

    def remove() -> None:
        with _listeners_lock:
            if callback in _listeners:
                _listeners.remove(callback)

    return remove


def _own_windows() -> list[int]:
    """Visible, titled top-level windows of this process (Windows only)."""
    import ctypes  # noqa: PLC0415
    from ctypes import wintypes  # noqa: PLC0415

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    pid = os.getpid()
    found: list[int] = []

    def _cb(hwnd, _lparam):  # noqa: ANN001, ANN202
        owner = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        titled = user32.GetWindowTextLengthW(hwnd) > 0
        if owner.value == pid and user32.IsWindowVisible(hwnd) and titled:
            found.append(int(hwnd))
        return True

    user32.EnumWindows(ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)(_cb), 0)
    return found


def _refresh_windows(ico: Path) -> int:
    from dodaios.desktop_shell import icon_utils  # noqa: PLC0415

    applied = 0
    for hwnd in _own_windows():
        # The relaunch icon is stamped once per window; a new icon needs a new stamp.
        icon_utils._RELAUNCH_STAMPED.discard(hwnd)
        if icon_utils.set_window_icon_by_hwnd(hwnd, ico):
            applied += 1
    return applied


def _refresh_dock(png: Path | None) -> None:
    if png is None or not png.is_file():
        return
    try:
        from AppKit import NSApplication, NSImage  # noqa: PLC0415
        from PyObjCTools import AppHelper  # noqa: PLC0415
    except ImportError as exc:
        logger.debug("AppKit unavailable; Dock icon not refreshed: {}", exc)
        return

    def _apply() -> None:
        image = NSImage.alloc().initWithContentsOfFile_(str(png))
        if image is not None:
            NSApplication.sharedApplication().setApplicationIconImage_(image)

    AppHelper.callAfter(_apply)


def refresh_app_icon(*, enabled: bool | None = None, pet_id: str | None = None) -> Path:
    """Put the current choice on the open windows, the Dock and the tray.

    Blocking (it may draw the icon the first time); call it off the event
    loop. Returns the ``.ico`` now in use. Never raises.
    """
    ico = window_icon_path(enabled=enabled, pet_id=pet_id)
    try:
        if sys.platform == "win32":
            logger.debug("App icon {} applied to {} window(s)", ico.name, _refresh_windows(ico))
        elif sys.platform == "darwin":
            _refresh_dock(window_icon_png(enabled=enabled, pet_id=pet_id))
    except Exception as exc:  # noqa: BLE001  # broad-except: windows keep their icon; logged
        logger.warning("App icon could not be applied to the windows: {}", exc)
    with _listeners_lock:
        listeners = list(_listeners)
    for callback in listeners:
        try:
            callback()
        except Exception as exc:  # noqa: BLE001  # broad-except: one surface never stops the rest
            logger.warning("App icon listener failed: {}", exc)
    return ico
