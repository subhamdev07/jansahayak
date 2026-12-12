from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from collections import defaultdict
from threading import Lock
from typing import Any

from fastapi import HTTPException, Request, Response

SESSION_COOKIE_NAME = "js_session"
OWNED_CASES_COOKIE = "js_owned_cases"
OWNED_WATCHLISTS_COOKIE = "js_owned_watchlists"
STUDENT_IDLE_TIMEOUT_SECONDS = 300
OFFICER_SESSION_TTL_SECONDS = 43200

_FALLBACK_SESSION_SECRET = secrets.token_hex(32)
_FALLBACK_AADHAAR_PEPPER = "jan-sahayak-local-aadhaar-pepper-v1"
_RATE_BUCKETS: dict[str, list[float]] = defaultdict(list)
_RATE_LOCK = Lock()


def _session_secret() -> bytes:
    val = os.getenv("JAN_SAHAYAK_SESSION_SECRET") or _FALLBACK_SESSION_SECRET
    return val.encode("utf-8")


def _aadhaar_pepper() -> bytes:
    val = os.getenv("AADHAAR_PEPPER") or _FALLBACK_AADHAAR_PEPPER
    return val.encode("utf-8")


def hmac_aadhaar(aadhaar: str) -> str:
    clean = aadhaar.strip()
    return hmac.new(_aadhaar_pepper(), clean.encode("utf-8"), hashlib.sha256).hexdigest()


def legacy_sha256_aadhaar(aadhaar: str) -> str:
    return hashlib.sha256(aadhaar.strip().encode("utf-8")).hexdigest()


def _sign_payload(payload: dict[str, Any]) -> str:
    raw = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    b64 = base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")
    sig = hmac.new(_session_secret(), b64.encode("ascii"), hashlib.sha256).hexdigest()
    return f"{b64}.{sig}"


def _verify_payload(token: str | None) -> dict[str, Any] | None:
    if not token or "." not in token:
        return None
    b64, sig = token.split(".", 1)
    expected_sig = hmac.new(_session_secret(), b64.encode("ascii"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig, expected_sig):
        return None
    try:
        padded = b64 + "=" * (-len(b64) % 4)
        data = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8"))
    except Exception:
        return None
    exp = data.get("exp")
    if isinstance(exp, (int, float)) and time.time() > exp:
        return None
    return data


def create_session_token(
    *,
    sub: str,
    role: str,
    name: str,
    parent_id: str = "",
    ttl_seconds: int | None = None,
) -> str:
    ttl = ttl_seconds if ttl_seconds is not None else (STUDENT_IDLE_TIMEOUT_SECONDS if role == "student" else OFFICER_SESSION_TTL_SECONDS)
    now = int(time.time())
    return _sign_payload(
        {
            "sub": sub,
            "role": role,
            "name": name,
            "parent_id": parent_id,
            "iat": now,
            "exp": now + ttl,
            "jti": secrets.token_hex(8),
        }
    )


def set_session_cookie(response: Response, token: str, max_age: int = OFFICER_SESSION_TTL_SECONDS) -> None:
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        httponly=True,
        samesite="lax",
        path="/",
        max_age=max_age,
    )


def clear_session_cookie(response: Response) -> None:
    response.delete_cookie(key=SESSION_COOKIE_NAME, path="/")


def get_session(request: Request) -> dict[str, Any] | None:
    tok = request.cookies.get(SESSION_COOKIE_NAME)
    if not tok:
        auth = request.headers.get("authorization") or ""
        if auth.lower().startswith("bearer "):
            tok = auth[7:].strip()
    return _verify_payload(tok)


def refresh_student_session(request: Request, response: Response) -> dict[str, Any] | None:
    sess = get_session(request)
    if not sess or sess.get("role") != "student":
        return sess
    fresh = create_session_token(
        sub=str(sess["sub"]),
        role="student",
        name=str(sess.get("name", "")),
        parent_id=str(sess.get("parent_id", "")),
        ttl_seconds=STUDENT_IDLE_TIMEOUT_SECONDS,
    )
    set_session_cookie(response, fresh, max_age=STUDENT_IDLE_TIMEOUT_SECONDS)
    return sess


def require_student_or_officer(request: Request) -> dict[str, Any]:
    sess = get_session(request)
    if not sess:
        raise HTTPException(
            status_code=401,
            detail="Student login required (session expired after 5 minutes of inactivity). Please sign in.",
        )
    if sess.get("role") not in {"student", "officer"}:
        raise HTTPException(status_code=403, detail="Student or Officer authentication required.")
    return sess


def require_officer(request: Request) -> dict[str, Any]:
    sess = get_session(request)
    if not sess:
        raise HTTPException(status_code=401, detail="Officer authentication required.")
    if sess.get("role") != "officer":
        raise HTTPException(status_code=403, detail="Officer role required.")
    return sess


def get_owned_ids(request: Request, cookie_name: str) -> list[str]:
    data = _verify_payload(request.cookies.get(cookie_name))
    if not data or not isinstance(data.get("ids"), list):
        return []
    return [str(x) for x in data["ids"]]


def add_owned_id(request: Request, response: Response, cookie_name: str, item_id: str) -> None:
    ids = get_owned_ids(request, cookie_name)
    if item_id not in ids:
        ids = (ids + [item_id])[-25:]
    token = _sign_payload({"ids": ids, "exp": int(time.time()) + 86400 * 7})
    response.set_cookie(
        key=cookie_name,
        value=token,
        httponly=True,
        samesite="lax",
        path="/",
        max_age=86400 * 7,
    )


def client_ip(request: Request) -> str:
    if request.client and request.client.host:
        return request.client.host
    return "local"


def check_rate_limit(scope: str, key: str, max_requests: int = 30, window_seconds: int = 60) -> None:
    bucket_key = f"{scope}:{key}"
    now = time.monotonic()
    cutoff = now - window_seconds
    with _RATE_LOCK:
        recent = [t for t in _RATE_BUCKETS[bucket_key] if t > cutoff]
        if len(recent) >= max_requests:
            _RATE_BUCKETS[bucket_key] = recent
            raise HTTPException(status_code=429, detail="Too many requests. Please wait a moment and try again.")
        recent.append(now)
        _RATE_BUCKETS[bucket_key] = recent
        if len(_RATE_BUCKETS) > 1000:
            stale = [k for k, vals in _RATE_BUCKETS.items() if not vals or vals[-1] <= cutoff]
            for k in stale:
                del _RATE_BUCKETS[k]
