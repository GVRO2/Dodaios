"""Shared commit path for phone decisions (T5).

A submission travels: grant recheck → live projection → ledger reservation →
dispatch through the SAME service methods the desktop uses → intent outcome.
The ledger's ``reserve`` is the once-only gate: a retried ``operation_id``
returns the stored receipt instead of a second effect, and a changed payload
under the same id conflicts. Anything the phone cannot honestly deliver comes
back ``desktop_required``/error — never a widened permission.
"""

from __future__ import annotations

import asyncio
import uuid
from typing import Any

from dodaios.agent_chat.decision_ledger import (
    DECISION_PENDING,
    DECISION_RESOLVED,
    INTENT_ACKNOWLEDGED,
    INTENT_DISPATCHING,
    INTENT_EXPIRED,
    INTENT_UNCERTAIN,
    DecisionLedger,
    LedgerError,
)
from dodaios.mobile import decisions as decisions_mod


class SubmitError(Exception):
    """A refused submission; ``status`` is the HTTP code the route returns."""

    def __init__(self, status: int, message: str, *, code: str = "") -> None:
        super().__init__(message)
        self.status = status
        self.code = code or str(status)


def _ledger(service: Any) -> DecisionLedger:
    return DecisionLedger(service.store)


def _fresh_device(device_id: str) -> Any | None:
    """Re-read the grant at commit time: a revoked phone stops here (AC-10)."""
    from dodaios.mobile.devices import get_devices

    try:
        for device in get_devices().devices():
            if device.id == device_id:
                return device
    except Exception:  # noqa: BLE001 — an unreadable store denies the commit
        return None
    return None


def _receipt_json(receipt: dict[str, Any]) -> dict[str, Any]:
    from datetime import UTC, datetime

    return {
        "receipt_id": receipt["receipt_id"],
        "operation_id": receipt["operation_id"],
        "decision_id": receipt["decision_id"],
        "revision": receipt["revision"],
        "outcome": receipt["outcome"],
        "dispatch_state": receipt["dispatch_state"],
        "accepted_at": datetime.fromtimestamp(
            receipt["accepted_ms"] / 1000, tz=UTC
        ).isoformat(),
    }


def _source_of(decision_id: str) -> tuple[str, str]:
    """``q_<id>``/``a_<id>``/``p_<id>`` -> (kind, source_id)."""
    prefix, _, source = decision_id.partition("_")
    kind = {"q": "question", "a": "approval", "p": "plan"}.get(prefix, "")
    return kind, source


async def _dispatch(
    service: Any, item: dict[str, Any], body: dict[str, Any]
) -> bool:
    """Deliver the accepted decision through the shared service path.

    Returns False when the live waiter is gone — the caller marks the intent
    ``uncertain`` rather than pretending delivery.
    """
    sid = item["session_id"]
    kind, source = _source_of(item["id"])
    try:
        if kind == "question":
            answers = body.get("answers")
            if not isinstance(answers, list):
                raise SubmitError(422, "answers must be a list.")
            if _is_live_question(service, sid, source):
                return bool(service.submit_questions(sid, source, answers))
            return bool(
                await service.submit_turn_question(sid, source, answers)
            )
        if kind == "approval":
            once = body.get("decision")
            if once not in ("allow_once", "deny_once"):
                raise SubmitError(422, "decision must be allow_once or deny_once.")
            return service.resolve_approval(
                sid, source, "allow" if once == "allow_once" else "deny"
            )
    except SubmitError:
        raise
    except (ValueError, IndexError) as exc:
        raise SubmitError(422, str(exc)) from exc
    except Exception as exc:  # noqa: BLE001 — delivery failure is uncertain, not accepted
        raise SubmitError(503, "The decision could not be delivered.") from exc
    return False


def _is_live_question(service: Any, session_id: str, question_id: str) -> bool:
    questions = getattr(service, "_questions", {}) or {}
    open_q = questions.get(question_id)
    return (
        open_q is not None
        and not getattr(open_q, "done", True)
        and open_q.session_id == session_id
    )


async def submit(
    service: Any,
    device: Any,
    decision_id: str,
    *,
    operation_id: str | None,
    revision: str,
    payload: dict[str, Any],
) -> dict[str, Any]:
    """Commit one phone decision; returns the Receipt-shaped dict.

    ``payload`` is the canonical submission (answers or decision) used both
    for the receipt digest and the dispatch.
    """
    if not device.has_decision_grant():
        raise SubmitError(403, "This phone has no decision grant.")
    fresh = _fresh_device(device.id)
    if fresh is None or not fresh.has_decision_grant():
        raise SubmitError(401, "This phone is not paired.")
    device = fresh

    operation_id = (operation_id or "").strip() or uuid.uuid4().hex
    if len(operation_id) > 64:
        raise SubmitError(422, "operation_id is too long.")

    item = await _find_current(service, device, decision_id)
    if item is None:
        raise SubmitError(404, "No such pending decision.")
    if item["state"] != "pending":
        raise SubmitError(409, "This decision is not pending.")
    if item["revision"] != revision:
        raise SubmitError(409, "This decision changed; review it again.")
    kind, _source = _source_of(item["id"])
    if kind == "plan":
        raise SubmitError(409, "This decision needs the desktop.")
    caps = item.get("capabilities") or {}
    if kind == "question" and not caps.get("answer"):
        raise SubmitError(409, "This decision cannot be answered here.")
    if kind == "approval" and not (
        caps.get("allow_once") or caps.get("deny_once")
    ):
        raise SubmitError(409, "This decision needs the desktop.")

    ledger = _ledger(service)
    # Self-heal intents orphaned by a restart before this commit (AC-09).
    ledger.recover()
    kind_name, source_id = _source_of(item["id"])
    ledger.register_decision(
        decision_id=item["id"],
        session_id=item["session_id"],
        source_kind=kind_name,
        source_id=source_id,
        revision=item["revision"],
        state=DECISION_PENDING,
        capabilities=caps,
    )
    try:
        receipt, created = ledger.reserve(
            device_id=device.id,
            credential_epoch=device.credential_epoch,
            operation_id=operation_id,
            decision_id=item["id"],
            revision=revision,
            payload=payload,
        )
    except LedgerError as exc:
        raise SubmitError(
            {"not_found": 404, "conflict": 409, "stale": 409, "expired": 410}.get(
                exc.kind, 409
            ),
            str(exc),
        ) from exc

    if not created:
        # The same operation already committed: return its stored receipt.
        return _receipt_json(receipt)

    ledger.mark_intent(receipt["receipt_id"], INTENT_DISPATCHING)
    try:
        delivered = await _dispatch(service, item, payload)
    except SubmitError:
        # Validation failed before any effect: the reservation is void.
        ledger.mark_intent(receipt["receipt_id"], INTENT_EXPIRED)
        ledger.set_receipt_outcome(receipt["receipt_id"], "expired")
        ledger.set_decision_state(item["id"], DECISION_PENDING)
        raise
    if not delivered:
        # The waiter vanished between projection and dispatch: uncertain,
        # never a silent second chance.
        ledger.mark_intent(receipt["receipt_id"], INTENT_UNCERTAIN)
        raise SubmitError(410, "This decision is no longer pending.")
    ledger.mark_intent(receipt["receipt_id"], INTENT_ACKNOWLEDGED)
    ledger.set_decision_state(item["id"], DECISION_RESOLVED)
    fresh_receipt = ledger.get_receipt(receipt["receipt_id"]) or receipt
    return _receipt_json(fresh_receipt)


async def _find_current(
    service: Any, device: Any, decision_id: str
) -> dict[str, Any] | None:
    """The live projection of ``decision_id`` if the device may see it."""
    return await asyncio.to_thread(
        decisions_mod.find_decision, service, device.session_ids, decision_id
    )


def receipt_for_operation(
    service: Any, device: Any, operation_id: str
) -> dict[str, Any] | None:
    """Read-only reconciliation for a lost first response (AC-09)."""
    if not device.has_decision_grant():
        return None
    receipt = _ledger(service).receipt_for_operation(
        device.id, device.credential_epoch, operation_id
    )
    return _receipt_json(receipt) if receipt else None


def receipt_by_id(service: Any, device: Any, receipt_id: str) -> dict[str, Any] | None:
    if not device.has_decision_grant():
        return None
    receipt = _ledger(service).get_receipt(receipt_id)
    if receipt is None or receipt["device_id"] != device.id:
        return None
    if receipt["credential_epoch"] != device.credential_epoch:
        return None
    return _receipt_json(receipt)


__all__ = [
    "SubmitError",
    "receipt_by_id",
    "receipt_for_operation",
    "submit",
]
