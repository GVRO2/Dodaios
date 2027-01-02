"""Conductor job-news voice announcer helpers shared by desktop_app and desktop_boot."""

from __future__ import annotations

import inspect
from collections.abc import Callable
from contextlib import suppress
from typing import Any

from dodaios.i18n import catalog as i18n_catalog

#: Localized spoken templates for Conductor job news events.
_CONDUCTOR_NEWS_PHRASES: dict[str, dict[str, str]] = i18n_catalog.nested_table(
    "ui.desktop.conductor_news_phrases"
)


def _conductor_news_sentence(kind: str, job_name: str, language: str) -> str:
    """Render one piece of Conductor news as a plain, speakable sentence.

    Returns ``""`` for an unknown kind or a nameless job — an announcement
    that cannot say WHICH job it means is worse than no announcement.
    """
    phrases = _CONDUCTOR_NEWS_PHRASES.get(kind)
    if phrases is None:
        return ""
    name = " ".join(str(job_name or "").split())
    if not name:
        return ""
    return phrases.get(language, phrases["en"]).format(name=name)


def _make_conductor_announcer(
    bus: Any,
    brain_ref: Callable[[], Any],
    reply_language_ref: Callable[[], str],
) -> Callable[[str, dict[str, Any]], Any]:
    """Build the Conductor ``on_event`` callback that speaks its news.

    Everything except ``job.news`` is ignored here: the ``run.*`` lifecycle
    stream belongs to the dashboard, not to the voice. The callback is a
    coroutine function, so ``Runner._emit`` schedules it as its own task and
    the Conductor run loop never waits on the bus, the brain, or TTS.
    """

    async def _on_conductor_event(event: str, payload: dict[str, Any]) -> None:
        from conductor import NEWS_EVENT

        if event != NEWS_EVENT or bus is None:
            return
        from dodaios.core.events import AnnouncementRequested
        from dodaios.core.turn_language import (
            DEFAULT_LOCALE,
            resolve_output_language,
        )

        brain: Any = None
        with suppress(Exception):
            brain = brain_ref()
        pin = ""
        with suppress(Exception):
            pin = reply_language_ref() or ""
        language = resolve_output_language(
            pin,
            "",
            "",
            default=DEFAULT_LOCALE,
            conversation_language=getattr(brain, "conversation_language", ""),
        )
        text = _conductor_news_sentence(
            str(payload.get("kind") or ""),
            str(payload.get("job_name") or ""),
            language,
        )
        if not text:
            return
        try:
            result = bus.publish(
                AnnouncementRequested(
                    source_layer="desktop_app.conductor",
                    text=text,
                    language=language,
                    priority="normal",
                    kind="subagent",
                    detail=str(payload.get("detail") or "").strip() or None,
                )
            )
            if inspect.isawaitable(result):
                await result
        except Exception as exc:  # noqa: BLE001 — news is never worth a crash
            from loguru import logger as _clog

            _clog.opt(exception=exc).warning("Conductor announcement could not be published")

    return _on_conductor_event
