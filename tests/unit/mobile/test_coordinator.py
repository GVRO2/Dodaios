"""TP-06/TP-07: once-only commits, reconciliation and revocation races."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from dodaios.agent_chat.questions import QuestionOption, QuestionSpec
from dodaios.agent_chat.store import AgentChatStore
from dodaios.mobile import coordinator


class _Future:
    def done(self) -> bool:
        return False


def _device(**over: Any) -> Any:
    base = {
        "id": "dev1",
        "credential_epoch": 3,
        "session_ids": ["s1"],
        "has_decision_grant": lambda: True,
    }
    base.update(over)
    return SimpleNamespace(**base)


def _spec() -> QuestionSpec:
    return QuestionSpec(
        question="Pick one", options=(QuestionOption("A"), QuestionOption("B"))
    )


def _open_question(sid: str, qid: str = "q1") -> Any:
    return SimpleNamespace(
        session_id=sid,
        specs=(_spec(),),
        answers=[None],
        done=False,
        turn_id="t1",
    )


def _service(store: AgentChatStore, **over: Any) -> Any:
    svc = SimpleNamespace()
    svc.store = store
    svc._questions = over.get("questions", {})
    svc._TURN_PROMPT_TAIL = 2000
    svc._approvals = over.get("approvals", {})
    svc._approval_session = over.get("approval_session", {})
    svc._approval_call = over.get(
        "approval_call", {"a1": ("run_command", {"command": "ls"}, "Run ls")}
    )
    svc.deferred_approvals = SimpleNamespace(pending=lambda sid: [], get=lambda aid: None)
    calls = {"questions": [], "approvals": []}

    def _card(session_id, name, args, summary):
        return {
            "brief": "Run ls",
            "where": "work",
            "preview": {"fields": [{"key": "command", "label": "Command", "value": "ls"}]},
        }

    svc._approval_card = _card

    def submit_questions(session_id, question_id, answers):
        calls["questions"].append((session_id, question_id, list(answers)))
        if over.get("question_result", True) is False:
            return False
        if over.get("question_raises"):
            raise ValueError("send one answer per question (1)")
        return True

    def resolve_approval(session_id, approval_id, decision, **kw):
        calls["approvals"].append((session_id, approval_id, decision))
        return over.get("approval_result", True)

    svc.submit_questions = submit_questions
    svc.resolve_approval = resolve_approval
    svc.calls = calls

    async def submit_turn_question(session_id, question_id, answers, **kw):
        calls["questions"].append((session_id, question_id, list(answers)))
        return over.get("turn_result", True)

    svc.submit_turn_question = submit_turn_question
    return svc


@pytest.fixture
def env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    store = AgentChatStore(tmp_path / "chat.db")
    store.create_session(
        provider="p", model="m", effort="", cwd=str(tmp_path), title="Chat", session_id="s1"
    )
    device = _device()
    monkeypatch.setattr(
        "dodaios.mobile.devices.get_devices",
        lambda: SimpleNamespace(devices=lambda: [device]),
    )
    return SimpleNamespace(store=store, device=device)


def _answers_body() -> dict[str, Any]:
    return {"answers": [{"option_index": 0}]}


def _submit(svc, device, decision_id, **kw):
    import asyncio

    payload = kw.pop("payload", _answers_body())
    return asyncio.run(
        coordinator.submit(
            svc,
            device,
            decision_id,
            operation_id=kw.pop("operation_id", "op-1"),
            revision=kw.pop("revision"),
            payload=payload,
        )
    )


def _current_revision(svc, device, decision_id: str) -> str:
    from dodaios.mobile import decisions as decisions_mod

    return decisions_mod.find_decision(svc, device.session_ids, decision_id)["revision"]


def test_question_submit_commits_once_and_retry_returns_same_receipt(env) -> None:
    svc = _service(env.store, questions={"q1": _open_question("s1")})
    dev = env.device
    rev = _current_revision(svc, dev, "q_q1")
    first = _submit(svc, dev, "q_q1", revision=rev)
    assert first["outcome"] == "accepted"
    assert first["dispatch_state"] == "acknowledged"
    assert len(svc.calls["questions"]) == 1

    again = _submit(svc, dev, "q_q1", revision=rev)
    assert again["receipt_id"] == first["receipt_id"]
    assert len(svc.calls["questions"]) == 1  # no extra continuation (AC-08)


def test_conflicting_payload_under_same_operation_conflicts(env) -> None:
    svc = _service(env.store, questions={"q1": _open_question("s1")})
    dev = env.device
    rev = _current_revision(svc, dev, "q_q1")
    _submit(svc, dev, "q_q1", revision=rev)
    with pytest.raises(coordinator.SubmitError) as err:
        _submit(
            svc,
            dev,
            "q_q1",
            revision=rev,
            payload={"answers": [{"option_index": 1}]},
        )
    assert err.value.status == 409


def test_stale_revision_and_unknown_decision_fail_closed(env, monkeypatch) -> None:
    svc = _service(env.store, questions={"q1": _open_question("s1")})
    dev = env.device
    with pytest.raises(coordinator.SubmitError) as stale:
        _submit(svc, dev, "q_q1", revision="deadbeef")
    assert stale.value.status == 409
    with pytest.raises(coordinator.SubmitError) as missing:
        _submit(svc, dev, "q_nope", revision="x")
    assert missing.value.status == 404
    # A stored grant whose enrollment does not cover the session sees nothing.
    narrow = _device(session_ids=["other"])
    monkeypatch.setattr(
        "dodaios.mobile.devices.get_devices",
        lambda: SimpleNamespace(devices=lambda: [narrow]),
    )
    with pytest.raises(coordinator.SubmitError) as unenrolled:
        _submit(svc, narrow, "q_q1", revision="x")
    assert unenrolled.value.status == 404


def test_revoked_or_grantless_device_is_denied(env, monkeypatch) -> None:
    svc = _service(env.store, questions={"q1": _open_question("s1")})
    rev = _current_revision(svc, env.device, "q_q1")
    monkeypatch.setattr(
        "dodaios.mobile.devices.get_devices",
        lambda: SimpleNamespace(devices=lambda: []),
    )
    with pytest.raises(coordinator.SubmitError) as revoked:
        _submit(svc, env.device, "q_q1", revision=rev)
    assert revoked.value.status == 401

    legacy = _device(has_decision_grant=lambda: False)
    with pytest.raises(coordinator.SubmitError) as no_grant:
        _submit(svc, legacy, "q_q1", revision=rev)
    assert no_grant.value.status == 403


def test_approval_allow_once_dispatches_through_shared_path(env) -> None:
    svc = _service(
        env.store,
        approvals={"a1": _Future()},
        approval_session={"a1": "s1"},
    )
    dev = env.device
    rev = _current_revision(svc, dev, "a_a1")
    receipt = _submit(
        svc,
        dev,
        "a_a1",
        revision=rev,
        payload={"decision": "allow_once"},
    )
    assert receipt["dispatch_state"] == "acknowledged"
    assert svc.calls["approvals"] == [("s1", "a1", "allow")]


def test_missing_waiter_is_uncertain_never_replayed(env) -> None:
    svc = _service(env.store, questions={"q1": _open_question("s1")}, question_result=False)
    dev = env.device
    rev = _current_revision(svc, dev, "q_q1")
    with pytest.raises(coordinator.SubmitError) as err:
        _submit(svc, dev, "q_q1", revision=rev)
    assert err.value.status == 410
    assert len(svc.calls["questions"]) == 1
    found = coordinator.receipt_for_operation(svc, dev, "op-1")
    assert found is not None
    assert found["dispatch_state"] == "uncertain"


def test_invalid_answers_expire_the_reservation_without_effect(env) -> None:
    svc = _service(env.store, questions={"q1": _open_question("s1")}, question_raises=True)
    dev = env.device
    rev = _current_revision(svc, dev, "q_q1")
    with pytest.raises(coordinator.SubmitError) as err:
        _submit(svc, dev, "q_q1", revision=rev, payload={"answers": []})
    assert err.value.status == 422
    found = coordinator.receipt_for_operation(svc, dev, "op-1")
    assert found is not None
    assert found["outcome"] == "expired"
    assert found["dispatch_state"] == "expired"


def test_receipt_lookup_is_scoped_to_the_owning_device(env) -> None:
    svc = _service(env.store, questions={"q1": _open_question("s1")})
    dev = env.device
    rev = _current_revision(svc, dev, "q_q1")
    receipt = _submit(svc, dev, "q_q1", revision=rev)
    assert coordinator.receipt_by_id(svc, dev, receipt["receipt_id"]) is not None
    other = _device(id="dev2", credential_epoch=9, session_ids=["s1"])
    assert coordinator.receipt_by_id(svc, other, receipt["receipt_id"]) is None
    assert coordinator.receipt_for_operation(svc, other, "op-1") is None
