"""Pairing and grant routes of the native Nelson companion (BL-010 T15).

The challenge, list and revoke routes sit behind the owner's session like any
desktop route. Redeem and refresh carry no owner session: they authenticate
inside the handler, only over HTTPS from the local network, with a one-use
challenge or the phone's own token and device-key proof. A PWA phone token is
never accepted here, and a native token is accepted nowhere else.
"""

from __future__ import annotations

import logging
import threading
import uuid
from typing import Annotated

from fastapi import APIRouter, Header, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from dodaios.core.paths import user_data_dir
from dodaios.mobile.native_grants import NativeGrantError, NativeGrantStore
from dodaios.ui.web.mobile_routes import _client_is_private

log = logging.getLogger("dodaios.ui.web.native_routes")

router = APIRouter(tags=["nelson-native"])

_STORE: NativeGrantStore | None = None
_STORE_LOCK = threading.Lock()
#: ``https://<lan address>:<port>`` of the native listener while it runs.
_LISTENER_ORIGIN: str | None = None


def get_native_grants() -> NativeGrantStore:
    global _STORE
    with _STORE_LOCK:
        if _STORE is None:
            _STORE = NativeGrantStore(user_data_dir() / "nelson" / "native_grants.sqlite3")
        return _STORE


def set_native_grants(store: NativeGrantStore | None) -> None:
    """Test hook: swap the process-wide store."""
    global _STORE
    with _STORE_LOCK:
        _STORE = store


def set_listener_origin(origin: str | None) -> None:
    """Called by the native HTTPS listener when it starts and stops."""
    global _LISTENER_ORIGIN
    _LISTENER_ORIGIN = origin


def _certificate_sha256() -> str:
    from dodaios.mobile import native_tls
    from dodaios.society.credentials import OsSecrets

    return native_tls.load_or_create(user_data_dir() / "nelson", OsSecrets()).sha256


def _error(code: str, status: int, message: str = "") -> JSONResponse:
    return JSONResponse(
        {"code": code, "message": (message or code.replace("_", " "))[:256],
         "trace_id": str(uuid.uuid4())},
        status_code=status,
        headers={"Cache-Control": "no-store"},
    )


def _ok(value: object) -> JSONResponse:
    return JSONResponse(value, headers={"Cache-Control": "no-store"})


def _idempotency(key: str | None) -> str | None:
    try:
        return str(uuid.UUID(key or ""))
    except ValueError:  # not a UUID: the caller answers 400 idempotency_key_required
        return None


def _local_https(request: Request) -> bool:
    return request.url.scheme == "https" and _client_is_private(request)


def _bearer(request: Request) -> str | None:
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    return token.strip() or None if scheme.lower() == "bearer" else None


class ScopeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    scopes: list[str] = Field(max_length=4)
    session_ids: list[str] = Field(max_length=20)
    subject: str | None = Field(default=None, max_length=64)


class Redeem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    challenge_id: str = Field(max_length=64)
    challenge: str = Field(max_length=512)
    device_public_key: str = Field(max_length=2048)
    proof: str = Field(max_length=2048)


class Refresh(BaseModel):
    model_config = ConfigDict(extra="forbid")
    device_id: str = Field(max_length=64)
    proof: str = Field(max_length=2048)


IdempotencyKey = Annotated[str | None, Header(alias="Idempotency-Key")]


@router.post("/api/nelson/native/pair/challenge", operation_id="createNativeChallenge")
def create_challenge(body: ScopeRequest, idempotency_key: IdempotencyKey = None) -> JSONResponse:
    key = _idempotency(idempotency_key)
    if key is None:
        return _error("idempotency_key_required", 400)
    if _LISTENER_ORIGIN is None:
        return _error("listener_off", 503, "The phone companion's local HTTPS listener is off.")
    try:
        fingerprint = _certificate_sha256()
        issued = get_native_grants().issue_challenge(
            scopes=body.scopes, session_ids=body.session_ids, subject=body.subject,
            idempotency_key=key, origin=_LISTENER_ORIGIN, certificate_sha256=fingerprint,
        )
    except NativeGrantError as exc:
        return _error(exc.code, exc.status)
    return _ok(issued)


@router.post("/api/nelson/native/pair/redeem", operation_id="redeemNativeChallenge")
def redeem_challenge(
    request: Request, body: Redeem, idempotency_key: IdempotencyKey = None
) -> JSONResponse:
    if not _local_https(request):
        return _error("local_https_required", 403)
    if _idempotency(idempotency_key) is None:
        return _error("idempotency_key_required", 400)
    try:
        grant, token = get_native_grants().redeem(
            challenge_id=body.challenge_id, challenge=body.challenge,
            device_public_key=body.device_public_key, proof=body.proof,
        )
    except NativeGrantError as exc:
        log.info("Native pairing refused: %s", exc.code)
        return _error(exc.code, exc.status)
    return _ok({"device_id": grant.device_id, "access_token": token,
                "expires_ms": grant.expires_ms, "scopes": list(grant.scopes)})


@router.post("/api/nelson/native/token/refresh", operation_id="refreshNativeCredential")
def refresh_token(request: Request, body: Refresh) -> JSONResponse:
    if not _local_https(request):
        return _error("local_https_required", 403)
    try:
        grant, token = get_native_grants().refresh(_bearer(request), body.device_id, body.proof)
    except NativeGrantError as exc:
        log.info("Native token refresh refused: %s", exc.code)
        return _error(exc.code, exc.status)
    return _ok({"device_id": grant.device_id, "access_token": token,
                "expires_ms": grant.expires_ms, "scopes": list(grant.scopes)})


@router.get("/api/nelson/native/devices", operation_id="listNativeDevices")
def list_devices() -> JSONResponse:
    return _ok({"devices": [grant.public() for grant in get_native_grants().devices()]})


@router.delete("/api/nelson/native/devices/{device_id}", operation_id="revokeNativeDevice")
def revoke_device(device_id: str, idempotency_key: IdempotencyKey = None) -> JSONResponse:
    if _idempotency(idempotency_key) is None:
        return _error("idempotency_key_required", 400)
    store = get_native_grants()
    if not store.revoke(device_id) and device_id not in {g.device_id for g in store.devices()}:
        return _error("not_found", 404)
    return _ok({"revoked": True})


__all__ = ["get_native_grants", "router", "set_listener_origin", "set_native_grants"]
