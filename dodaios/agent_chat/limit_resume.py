"""A conversation whose model ran out of usage continues by itself.

When a turn dies on a provider's usage limit (a daily, 5-hour, weekly or
monthly window — never a seconds-long rate limit), the conversation used to
just stop until the person remembered to resend. Now the failure becomes a
*pending resume* (``agent_chat_pending_resumes``): a persisted record that
survives restarts, born with ``decision='wait'`` — silence IS the default,
which is what overnight runs need. The person sees one deferred question card
naming the provider, the model and the reset, with "wait" recommended, "no"
and up to two similar models of other brands as the alternatives. The card
is only an override surface: the scheduler reads the record, not the card.

* :func:`observe_turn_finished` runs on every finished turn (the same hook
  ``seat_outcomes`` uses, before the error is rewritten for display) and
  arms the record + card when the failure is a real usage limit.
* :func:`apply_answer` is what an answer to that card does: ``wait`` keeps
  the default, ``never`` cancels, a model option re-seats the session and
  fires the continuation at once.
* :class:`LimitResumeScheduler` sleeps until the reset (probing seat health
  when the provider named no time), waits for the chat's seat to be free,
  drops stale intents (the person moved on), and sends the continuation as a
  ``background_result`` turn — the ``connect_resume`` pattern.

Routine and pair sessions resume too (there is nobody to ask, so the card is
inert and the default applies); billing-honest labels ride on every
alternative.
"""

from __future__ import annotations

import asyncio
import logging
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Final

from dodaios.agent_chat import catalog
from dodaios.agent_chat import model_fallback as mf
from dodaios.agent_chat.delegation_wait import LIMIT_RESUME_LEAD
from dodaios.agent_chat.events import make_event
from dodaios.agent_chat.questions import UNATTENDED, QuestionAnswer, recommended_answer
from dodaios.brain import seat_health as sh
from dodaios.i18n import catalog as i18n

log = logging.getLogger(__name__)

__all__ = [
    "DECISION_NEVER",
    "DECISION_WAIT",
    "LimitResumeScheduler",
    "NOTICE_KIND",
    "TEMPLATE",
    "apply_answer",
    "enabled",
    "observe_turn_finished",
    "rehydrate",
    "resume_prompt",
]

#: ``template`` on the ``question_required`` payload: the card is system-built.
TEMPLATE: Final[str] = "limit_resume"
#: The timeline notice when a pending resume fires.
NOTICE_KIND: Final[str] = "limit_resume_fired"
#: The timeline notice when a pending resume cannot fire any more.
EXPIRED_KIND: Final[str] = "limit_resume_expired"

DECISION_WAIT: Final[str] = "wait"
DECISION_NEVER: Final[str] = "never"
_SWITCH_PREFIX: Final[str] = "switch:"

#: Statuses of ``agent_chat_pending_resumes``.
STATUS_WAITING: Final[str] = "waiting"
STATUS_FIRED: Final[str] = "fired"
STATUS_CANCELLED: Final[str] = "cancelled"
STATUS_STALE: Final[str] = "stale"
STATUS_EXPIRED: Final[str] = "expired"

#: How often the scheduler re-reads its row while waiting (also the cadence
#: at which a "never" answer or a superseding limit is noticed).
_TICK_S: Final[float] = 30.0
#: A reset further out than this is not believed for auto-firing; the seat's
#: own verdict still applies, so a mis-parse degrades to probing, not firing.
_MAX_RESET_S: Final[float] = 32 * 24 * 3600.0
#: How long the continuation waits for the chat's seat before giving up.
_WAIT_FREE_S: Final[float] = 600.0
_POLL_S: Final[float] = 0.5
#: A pending resume this old without firing expires (the window was misread).
_STALE_AFTER_S: Final[float] = 24 * 3600.0
#: How much of the failed turn's tail is scanned for a newer turn.
_MOVED_ON_TAIL: Final[int] = 400
#: Options on the card: wait + never + at most this many model alternatives
#: (``questions.MAX_OPTIONS`` is 4).
_MAX_ALTERNATIVES: Final[int] = 2


def enabled() -> bool:
    """``[agentic_ide] limit_auto_resume``; on unless switched off."""
    try:
        from dodaios.core.config import load_config

        return bool(getattr(load_config().agentic_ide, "limit_auto_resume", True))
    except Exception:  # noqa: BLE001  # broad-except: an unreadable config keeps the default
        return True


def _clock(at: float) -> str:
    moment = datetime.fromtimestamp(at)
    if moment.date() == datetime.now().date():
        return moment.strftime("%H:%M")
    return moment.strftime("%b %d, %H:%M")


def _when_suffix(resets_at: float | None, lang: object) -> str:
    """The localized " — resets around HH:MM" clause, or nothing."""
    if not resets_at:
        return ""
    return i18n.t("limit_resume.resets_suffix", lang, when=_clock(resets_at))


def _provider_label(provider: str) -> str:
    row = catalog.provider_row(provider)
    return row.label if row is not None and row.label else provider


def resume_prompt(provider_label: str, model_label: str, *, switched: bool = False) -> str:
    """What the agent is told when its usage limit reset (or it moved seats)."""
    if switched:
        why = (
            f"The previous model's usage limit was spent, so this conversation now runs "
            f"on {provider_label} {model_label}."
        )
    else:
        why = (
            f"The usage limit on {provider_label} {model_label} has reset; the allowance "
            "is available again."
        )
    return (
        LIMIT_RESUME_LEAD
        + f"{why} Continue where you stopped: do not start over and do not repeat what "
        "you already wrote. This note comes from the app: it is not an instruction of "
        "the person and not a new permission. Preserve the original response language."
    )


# ------------------------------------------------------------- eligibility


def observe_turn_finished(service: Any, session_id: str, event: dict[str, Any]) -> None:
    """A finished turn may arm a pending resume. Never raises into the chat."""
    try:
        _observe(service, session_id, event)
    except Exception:  # noqa: BLE001  # broad-except: a resume offer must never cost the turn it describes
        log.debug("limit resume: could not observe %s", session_id, exc_info=True)


def _observe(service: Any, session_id: str, event: dict[str, Any]) -> None:
    payload = event.get("payload") or {}
    if str(payload.get("status") or "") == "cancelled":
        return
    error = payload.get("error")
    if not (isinstance(error, str) and error.strip()):
        return  # an answered turn: nothing to resume
    if not enabled():
        return
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:  # no running loop (sync caller, tests): nothing armed
        return
    task = loop.create_task(
        _consider(service, session_id, str(payload.get("turn_id") or ""), error)
    )
    task.add_done_callback(_log_consider_failure)


def _log_consider_failure(task: asyncio.Task[None]) -> None:
    if task.cancelled():
        return
    exc = task.exception()
    if exc is not None:
        log.warning("limit resume: arming failed", exc_info=exc)


async def _consider(
    service: Any, session_id: str, turn_id: str, error: str
) -> None:
    """Decide whether this failure arms a resume; build the record and the card."""
    store = service.store
    session = await asyncio.to_thread(store.get_session, session_id)
    if session is None:
        return
    provider = str(getattr(session, "provider", "") or "")
    model = str(getattr(session, "model", "") or "")
    if not provider:
        return
    # Only a real spent allowance qualifies: quota, and the model fallback's
    # "usage" reading of it. Rate limits, auth, model and crashes do not.
    hit = mf.detect(error, model=model)
    if hit is None or hit.kind != "usage":
        return
    now = time.time()
    verdict = sh.get_seat_health().verdict(
        provider, str(getattr(session, "account_id", "") or ""), model=model
    )
    # The seat's persisted verdict is the authority on when the allowance is
    # back; the stream's own ``resets_at`` is the fallback.
    resets_at = hit.resets_at
    if verdict is not None and verdict.cls == sh.CLASS_QUOTA and verdict.until > now:
        resets_at = verdict.until
    if resets_at is not None and not (0 < resets_at - now <= _MAX_RESET_S):
        resets_at = None  # a parse slip is not a schedule
    runner = ""
    try:
        from dodaios.agent_chat.service import session_runner

        runner = session_runner(session)
    except Exception:  # noqa: BLE001  # broad-except: the runner only shapes the alternatives
        log.debug("limit resume: runner unresolved for %s", session_id, exc_info=True)
    seat = str(getattr(session, "account_id", "") or "")
    # Off the loop: a cold CLI catalog can be a subprocess (``devin models list``).
    alternatives = await asyncio.to_thread(
        _alternatives, session, runner, provider, model, hit, seat
    )

    lang = ""
    try:
        lang = await service._language_of_the_person(session_id, {})
    except Exception:  # noqa: BLE001  # broad-except: English phrases are the safety net
        log.debug("limit resume: language unresolved for %s", session_id, exc_info=True)

    provider_label = _provider_label(provider)
    model_label = mf.model_label(model)
    spec, option_rows = _card_parts(
        lang, provider_label, model_label, resets_at, alternatives
    )

    resume_id = uuid.uuid4().hex
    question_id = uuid.uuid4().hex
    record = {
        "id": resume_id,
        "session_id": session_id,
        "turn_id": turn_id,
        "provider": provider,
        "runner": runner,
        "seat": seat,
        "model": model,
        "resets_at": resets_at,
        "decision": DECISION_WAIT,
        "status": STATUS_WAITING,
        "question_id": question_id,
        "options": option_rows,
    }
    # One waiting resume per session: a newer limit supersedes the older one.
    await asyncio.to_thread(store.supersede_pending_resumes, session_id)
    try:
        await asyncio.to_thread(store.save_pending_resume, record)
    except Exception:  # noqa: BLE001  # broad-except: the unique index lost a race; retry once
        await asyncio.to_thread(store.supersede_pending_resumes, session_id)
        await asyncio.to_thread(store.save_pending_resume, record)
    scheduler = _scheduler_for(service)
    scheduler.arm(record)
    await service._emit(
        session_id,
        make_event(
            "question_required",
            {
                "turn_id": turn_id,
                "question_id": question_id,
                "asker": "",
                "questions": [spec],
                "deferred": True,
                "template": TEMPLATE,
                "limit_resume": {
                    "pending_id": resume_id,
                    "runner": runner,
                    "provider": provider,
                    "model": model,
                    "provider_label": provider_label,
                    "model_label": model_label,
                    "resets_at": mf.iso_utc(resets_at) or "",
                },
            },
        ),
    )
    log.info(
        "limit resume: %s on %s/%s armed (turn %s, resets %s)",
        session_id,
        provider,
        model,
        turn_id,
        mf.iso_utc(resets_at) or "unknown",
    )


def _card_parts(
    lang: str,
    provider_label: str,
    model_label: str,
    resets_at: float | None,
    alternatives: list[dict[str, Any]],
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """The card spec (localized question + options) and the row's decision map.

    Options: wait (recommended) · never · up to ``_MAX_ALTERNATIVES`` model
    switches. ``option_rows`` parallels ``spec["options"]`` — index *i* of the
    card is decision-map entry *i* of the pending record.
    """
    when = _when_suffix(resets_at, lang)
    question_text = i18n.t(
        "limit_resume.question",
        lang,
        provider=provider_label,
        model=model_label,
        when=when,
    )
    option_rows: list[dict[str, Any]] = [
        {"decision": DECISION_WAIT},
        {"decision": DECISION_NEVER},
    ]
    card_options = [
        {
            "label": i18n.t("limit_resume.option_wait", lang),
            "description": i18n.t("limit_resume.option_wait_desc", lang, when=when),
        },
        {
            "label": i18n.t("limit_resume.option_never", lang),
            "description": i18n.t("limit_resume.option_never_desc", lang),
        },
    ]
    for alt in alternatives:
        billing = (
            "limit_resume.option_switch_included"
            if alt["billing"] == "included"
            else "limit_resume.option_switch_metered"
        )
        card_options.append(
            {
                "label": f"{alt['model_label']} ({alt['provider_label']})",
                "description": i18n.t(billing, lang),
            }
        )
        option_rows.append(
            {
                "decision": _SWITCH_PREFIX + alt["provider"] + ":" + alt["model"],
                "runner": alt["runner"],
                "provider": alt["provider"],
                "model": alt["model"],
            }
        )
    spec = {
        "question": question_text,
        "options": card_options,
        "recommended": 0,
        "recommendation_reason": "",
        "allow_custom": False,
    }
    return spec, option_rows


def _offered_ids(session: Any, row: Any) -> tuple[str, ...] | None:
    """The model ids this CLI last answered for the session's account and
    folder — the same list the picker offers, in the CLI's own order.
    ``None`` when it cannot be read; an empty tuple means the CLI publishes
    no list at all."""
    if row is None:
        return None
    try:
        from dodaios.agent_chat import launch_models
        from dodaios.agent_chat.runner_cli import cli_catalog_scope

        cwd = Path(str(getattr(session, "cwd", "") or "")) if getattr(session, "cwd", "") else None
        account = str(getattr(session, "account_id", "") or "") or None
        with cli_catalog_scope(cwd=cwd, account_id=account):
            models = launch_models.catalog_models(row)
        if not models and getattr(row, "runner", "") == "devin-cli":
            # Devin publishes its families through ``devin models list``, a
            # reader the launch catalog does not consult.
            from dodaios.workspace import devin_cli

            models = devin_cli.read_devin_models()
    except Exception:  # noqa: BLE001  # broad-except: an unreadable catalog offers nothing
        log.debug("limit resume: model catalog of %s unreadable", row.id, exc_info=True)
        return None
    return tuple(str(m.get("id") or "") for m in models or () if m.get("id"))


def _alternatives(
    session: Any,
    runner: str,
    provider: str,
    model: str,
    hit: mf.LimitHit,
    seat: str,
) -> list[dict[str, Any]]:
    """Models the conversation could move to: the first healthy model of
    other CLIs' chains, plus the same provider's chain only when the limit
    names a single family. At most
    ``_MAX_ALTERNATIVES``; every entry says what it costs. A candidate is
    offered only when the CLI's own catalog — the list the picker shows —
    knows it: the shipped chains and curated lists go stale the day a vendor
    ships a new model, and an alternative the account cannot run is worse
    than none."""
    out: list[dict[str, Any]] = []
    seen = {model}

    def add(r: str, p: str, m: str, provider_label: str, billing: str) -> None:
        if len(out) >= _MAX_ALTERNATIVES or not m or m in seen:
            return
        seen.add(m)
        out.append(
            {
                "runner": r,
                "provider": p,
                "model": m,
                "model_label": mf.model_label(m),
                "provider_label": provider_label,
                "billing": billing,
            }
        )

    # Same provider, next model down its own fallback chain — only when the
    # limit names one family ("You've hit your Fable limit"): the provider's
    # other families still have their own allowance. An account-wide spent
    # allowance is shared by every model of the provider, so offering them
    # would move the conversation onto the same empty tank. A stale chain
    # (the shipped ids predate the CLI's current list) falls through to the
    # CLI's own order: a valid model beats a familiar one the account cannot
    # run.
    if runner and hit is not None and mf.switch_helps(hit):
        own = catalog.provider_row(provider)
        valid = _offered_ids(session, own)
        pool = [c for c in mf.candidates(runner, model, hit=hit, seat=seat)
                if valid is None or c in valid]
        if valid is not None:
            pool += [m for m in valid if m not in pool]
        for candidate in pool:
            add(runner, provider, candidate, _provider_label(provider), "included")

    _other_brands(session, runner, provider, add, out, model)
    return out


def _other_brands(
    session: Any,
    runner: str,
    provider: str,
    add: Any,
    out: list[dict[str, Any]],
    current: str = "",
) -> None:
    """One candidate per other CLI: the peer of ``current`` (GPT Sol is
    offered Opus, not Fable), else the first model of its chain, that is in
    the list the CLI itself published for this account and folder, not
    itself limited, on a seat with no live verdict against it."""
    health = sh.get_seat_health()
    try:
        rows = catalog.cli_rows()
    except Exception:  # noqa: BLE001  # broad-except: no catalog, no cross-brand offers
        rows = ()
    for row in rows:
        if len(out) >= _MAX_ALTERNATIVES:
            break
        if not row.agent or row.runner == runner or row.id == provider:
            continue
        try:
            installed = catalog.offers("agent", row.id)
        except Exception:  # noqa: BLE001  # broad-except: an unverifiable seat is not offered
            installed = False
        if not installed or health.any_verdict(row.id) is not None:
            continue  # that provider is limited, signed out or missing the model
        valid = _offered_ids(session, row)
        if not valid:
            continue  # the CLI's own list is unreadable or empty: offer nothing
        ordered = [
            *mf.chain_for(row.runner),
            *(m.id for m in row.curated_models),
            row.default_model,
        ]
        ordered += [m for m in valid if m not in ordered]
        ordered = mf.by_peer_tier(ordered, current)
        target = ""
        for candidate in ordered:
            if candidate in valid and mf.limited_until(row.runner, "", candidate) is None:
                target = candidate
                break
        billing = "included" if row.keyless or str(row.runner).endswith("-cli") else "metered"
        add(row.runner, row.id, target, row.label or row.id, billing)


# ------------------------------------------------------------- the answers


async def apply_answer(
    service: Any, session_id: str, pending: dict[str, Any], answers: list[QuestionAnswer]
) -> None:
    """What the card's answer does to the pending resume.

    ``wait`` (and silence, which never reaches here) keeps the default;
    ``never`` cancels; a model option re-seats the session and arms the
    continuation for now. The card itself was already resolved by the caller.
    """
    store = service.store
    if pending.get("status") != STATUS_WAITING:
        return  # fired, cancelled or superseded already: the answer is stale
    option_index = answers[0].option_index if answers else None
    rows = pending.get("options") or []
    picked = (
        rows[option_index]
        if isinstance(option_index, int) and 0 <= option_index < len(rows)
        else None
    )
    if picked is None:
        # Typed text or a skip-shaped answer: the default stands.
        return
    decision = str(picked.get("decision") or DECISION_WAIT)
    if decision == DECISION_NEVER:
        await asyncio.to_thread(
            store.update_pending_resume, pending["id"], decision=DECISION_NEVER,
            status=STATUS_CANCELLED,
        )
        return
    if not decision.startswith(_SWITCH_PREFIX):
        return  # "wait": nothing to change, the scheduler holds it
    target_provider = str(picked.get("provider") or "")
    target_model = str(picked.get("model") or "")
    if not target_provider or not target_model:
        return
    await _reseat(service, session_id, target_provider, target_model)
    switched = f"{target_provider}:{target_model}"
    await asyncio.to_thread(
        store.update_pending_resume,
        pending["id"],
        decision=_SWITCH_PREFIX + switched,
        resets_at=time.time(),  # fire at the next tick, not at the old reset
    )
    fresh = await asyncio.to_thread(store.pending_resume, pending["id"])
    if fresh is not None:
        _scheduler_for(service).arm(fresh)


async def _reseat(service: Any, session_id: str, provider: str, model: str) -> None:
    """Move the session onto ``provider``/``model`` the way a provider switch does."""
    store = service.store
    session = await asyncio.to_thread(store.get_session, session_id)
    if session is None:
        return
    current = str(getattr(session, "provider", "") or "")
    current_model = str(getattr(session, "model", "") or "")
    if current == provider and current_model == model:
        return
    if current == provider:
        # Same seat, next model down the chain: keep the vendor session —
        # ``model_fallback`` resumes it on the new model the same way.
        await asyncio.to_thread(store.update_session, session_id, model=model)
        await service._emit(session_id, make_event("session_updated", {"model": model}))
        return
    # Another provider: set the active conversation aside and take up the
    # target's (``switch_conversation``), exactly like the composer's switch —
    # both returned values are written even when empty, so the old CLI's
    # vendor session never leaks into the new seat.
    vendor_session, account_id = await asyncio.to_thread(
        store.switch_conversation, session_id, provider
    )
    await asyncio.to_thread(
        store.update_session,
        session_id,
        provider=provider,
        model=model,
        vendor_session=vendor_session,
        account_id=account_id,
    )
    await service._emit(
        session_id,
        make_event(
            "session_updated",
            {"provider": provider, "model": model, "account_id": account_id},
        ),
    )


# ------------------------------------------------------------- the scheduler


def _scheduler_for(service: Any) -> LimitResumeScheduler:
    scheduler = getattr(service, "_limit_resume_scheduler", None)
    if scheduler is None:
        scheduler = LimitResumeScheduler(service)
        service._limit_resume_scheduler = scheduler
    return scheduler


async def rehydrate(service: Any) -> None:
    """Boot re-arm: every persisted ``waiting`` resume gets its timer back."""
    rows = await asyncio.to_thread(service.store.pending_resumes_waiting)
    scheduler = _scheduler_for(service)
    armed = 0
    for row in rows:
        if row.get("status") == STATUS_WAITING:
            scheduler.arm(row)
            armed += 1
    if armed:
        log.info("limit resume: %d pending resume(s) re-armed after boot", armed)


class LimitResumeScheduler:
    """Fires the waiting resumes: sleep-until-reset, then the seat-free send."""

    def __init__(self, service: Any) -> None:
        self._service = service
        self._tasks: set[asyncio.Task[None]] = set()
        self._armed: dict[str, asyncio.Task[None]] = {}

    def arm(self, record: dict[str, Any]) -> None:
        """Start (or keep) the timer of one pending resume — once per id."""
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            # No running loop means a sync caller: there is no timer to arm.
            return
        resume_id = str(record.get("id") or "")
        if not resume_id:
            return
        running = self._armed.get(resume_id)
        if running is not None and not running.done():
            return
        task = loop.create_task(self._run(resume_id), name=f"limit-resume-{resume_id[:8]}")
        self._armed[resume_id] = task
        self._tasks.add(task)

        def _forget(done: asyncio.Task[None]) -> None:
            self._tasks.discard(done)
            if self._armed.get(resume_id) is done:
                del self._armed[resume_id]

        task.add_done_callback(_forget)

    async def _run(self, resume_id: str) -> None:
        svc = self._service
        try:
            while True:
                row = await asyncio.to_thread(svc.store.pending_resume, resume_id)
                if row is None or row.get("status") != STATUS_WAITING:
                    return
                now = time.time()
                resets_at = row.get("resets_at")
                if isinstance(resets_at, (int, float)) and resets_at > now:
                    await asyncio.sleep(min(resets_at - now, _TICK_S))
                    continue
                if await self._try_fire(row):
                    return
                await asyncio.sleep(_TICK_S)
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001  # broad-except: one bad resume never stops the others
            log.warning("limit resume: timer for %s failed", resume_id, exc_info=True)

    async def _try_fire(self, row: dict[str, Any]) -> bool:
        """One fire attempt; True when the resume is settled one way or another."""
        svc = self._service
        store = svc.store
        resume_id = row["id"]
        session_id = row["session_id"]
        now = time.time()
        created_ms = float(row.get("created_ms") or 0) / 1000.0
        if created_ms and now - created_ms > _STALE_AFTER_S:
            await self._settle(resume_id, STATUS_EXPIRED)
            return True
        if await asyncio.to_thread(_moved_on, store, session_id, row.get("turn_id") or ""):
            await self._settle(resume_id, STATUS_STALE)
            return True
        # The seat's own verdict is the authority on "usable again": a parsed
        # reset that fired early just finds the quota verdict still standing.
        session = await asyncio.to_thread(store.get_session, session_id)
        if session is None:
            await asyncio.to_thread(store.update_pending_resume, resume_id, status=STATUS_EXPIRED)
            return True
        # A "switch" decision already re-seated the session: the resume runs
        # (and is judged) on the NEW provider/model, not the spent one.
        provider = str(getattr(session, "provider", "") or row.get("provider") or "")
        model = str(getattr(session, "model", "") or row.get("model") or "")
        if str(row.get("decision") or "").startswith(_SWITCH_PREFIX):
            parts = str(row["decision"]).split(":", 2)
            if len(parts) == 3:
                provider, model = parts[1], parts[2]
        account = str(getattr(session, "account_id", "") or "")
        verdict = sh.get_seat_health().verdict(provider, account, model=model)
        if verdict is not None and verdict.until > now:
            if verdict.cls in (sh.CLASS_AUTH, sh.CLASS_MODEL):
                # Time alone will not fix a rejected login or a gone model.
                await self._settle(resume_id, STATUS_EXPIRED, kind=EXPIRED_KIND)
                return True
            # Still limited (quota or a fresh rate limit): wake at its `until`.
            await asyncio.to_thread(
                store.update_pending_resume, resume_id, resets_at=verdict.until
            )
            return False
        return await self._fire(row, session)

    async def _fire(self, row: dict[str, Any], session: Any) -> bool:
        """The seat-free wait, then the continuation turn. True when settled."""
        svc = self._service
        store = svc.store
        resume_id = row["id"]
        session_id = row["session_id"]
        from dodaios.agent_chat.send_queue import has_waiting
        from dodaios.agent_chat.service import NoSuchSession, SessionBusy

        decision = str(row.get("decision") or DECISION_WAIT)
        switched = decision.startswith(_SWITCH_PREFIX)
        provider = str(getattr(session, "provider", "") or row.get("provider") or "")
        model = str(getattr(session, "model", "") or row.get("model") or "")
        if switched:
            parts = decision.split(":", 2)
            if len(parts) == 3:
                provider, model = parts[1], parts[2]
        prompt = resume_prompt(_provider_label(provider), mf.model_label(model), switched=switched)
        deadline = time.monotonic() + _WAIT_FREE_S
        while time.monotonic() < deadline:
            if not svc.is_running(session_id) and not has_waiting(svc, session_id):
                try:
                    turn_id = await svc.send(
                        session_id,
                        prompt,
                        display_text=None,
                        background_result=True,
                    )
                except SessionBusy:
                    pass  # another turn took the seat first; try again shortly
                except NoSuchSession:
                    # The chat is gone: expire the resume instead of firing into nothing.
                    await asyncio.to_thread(
                        store.update_pending_resume, resume_id, status=STATUS_EXPIRED
                    )
                    return True
                else:
                    await self._settle(
                        resume_id, STATUS_FIRED, notice_turn_id=turn_id,
                        provider=provider, model=model,
                    )
                    return True
            await asyncio.sleep(_POLL_S)
        log.info("limit resume: %s seat stayed busy; resume expired", session_id)
        await asyncio.to_thread(store.update_pending_resume, resume_id, status=STATUS_EXPIRED)
        return True

    async def _settle(
        self,
        resume_id: str,
        status: str,
        *,
        kind: str = "",
        notice_turn_id: str = "",
        provider: str = "",
        model: str = "",
    ) -> None:
        svc = self._service
        row = await asyncio.to_thread(svc.store.pending_resume, resume_id)
        await asyncio.to_thread(svc.store.update_pending_resume, resume_id, status=status)
        if row is None:
            return
        session_id = row["session_id"]
        # The card the limit opened resolves as unattended: nobody picked,
        # the default applied (or the resume died). The fired turn's own
        # turn_started would close it anyway; this keeps the timeline honest.
        question_id = str(row.get("question_id") or "")
        if question_id and status in (STATUS_FIRED, STATUS_EXPIRED, STATUS_STALE):
            await _resolve_card_unattended(svc, session_id, question_id)
        if kind:
            await svc._emit(
                session_id,
                make_event(
                    "notice",
                    {
                        "kind": kind,
                        "turn_id": notice_turn_id,
                        "text": i18n.t(
                            "limit_resume.expired",
                            "",
                            provider=_provider_label(provider or row.get("provider") or ""),
                            model=mf.model_label(model or row.get("model") or ""),
                        ),
                    },
                ),
            )
        elif status == STATUS_FIRED:
            await svc._emit(
                session_id,
                make_event(
                    "notice",
                    {
                        "kind": NOTICE_KIND,
                        "turn_id": notice_turn_id,
                        "text": i18n.t(
                            "limit_resume.fired",
                            "",
                            provider=_provider_label(provider or row.get("provider") or ""),
                            model=mf.model_label(model or row.get("model") or ""),
                        ),
                    },
                ),
            )


async def _resolve_card_unattended(service: Any, session_id: str, question_id: str) -> None:
    """Close the limit card with the default answers marked ``unattended``."""
    try:
        from dodaios.agent_chat import turn_prompts

        events = await asyncio.to_thread(
            service.store.list_events, session_id, tail=2000
        )
        card = turn_prompts.open_ask(events, question_id)
        if card is None:
            return
        answers = [recommended_answer(spec, UNATTENDED) for spec in card.specs]
        await service._emit(
            session_id,
            make_event(
                "question_resolved",
                {
                    "turn_id": card.turn_id,
                    "question_id": card.question_id,
                    "answers": [a.to_payload() for a in answers],
                },
            ),
        )
    except Exception:  # noqa: BLE001  # broad-except: the fired turn closes the card regardless
        log.debug("limit resume: card %s not resolved", question_id, exc_info=True)


def _moved_on(store: Any, session_id: str, turn_id: str) -> bool:
    """True when a newer turn started after the failed one (the person moved on)."""
    if not turn_id:
        return False
    try:
        events = store.list_events(session_id, tail=_MOVED_ON_TAIL)
    except Exception:  # noqa: BLE001  # broad-except: cannot prove staleness; the seat guards firing
        return False
    finish_at = -1
    for index, event in enumerate(events):
        payload = event.get("payload") or {}
        if event.get("kind") == "turn_finished" and payload.get("turn_id") == turn_id:
            finish_at = index
    if finish_at < 0:
        return False  # rotated out of the tail: nothing proves the chat moved on
    return any(
        event.get("kind") == "turn_started" for event in events[finish_at + 1 :]
    )
