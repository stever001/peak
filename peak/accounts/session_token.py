"""Signed, time-limited session tokens for the web application (``itsdangerous``).

The token carries a consultant id and, since Phase 236, the session generation it was issued under,
signed with ``PEAK_WEB_SECRET_KEY`` and valid for eight hours. Role, account status and the current
generation are re-read from the database on every request, so the token never grants a role by
itself, and every token is revoked at once when the consultant's generation moves on (password
change, reset, Admin "Revoke Sessions", suspension). A token issued before Phase 236 has no
generation and reads as generation 0, valid only until the first revocation. Logout clears the
cookie only. The secret is read from the environment only and is never printed.
"""

from __future__ import annotations

import os
from typing import Optional, Tuple

from itsdangerous import BadSignature, URLSafeTimedSerializer

SECRET_KEY_ENV = "PEAK_WEB_SECRET_KEY"
SESSION_MAX_AGE_SECONDS = 8 * 60 * 60
MIN_SECRET_LENGTH = 32
_SALT = "peak-web-session"


def get_secret_key() -> str:
    """Return the signing secret from the environment, or raise (naming the variable only)."""
    secret = os.environ.get(SECRET_KEY_ENV, "")
    if len(secret) < MIN_SECRET_LENGTH:
        raise RuntimeError(
            f"{SECRET_KEY_ENV} must be set to at least {MIN_SECRET_LENGTH} characters "
            f"(e.g. python3 -c 'import secrets; print(secrets.token_urlsafe(48))')."
        )
    return secret


def issue_session_token(consultant_id: str, secret_key: str, generation: int = 0) -> str:
    return URLSafeTimedSerializer(secret_key, salt=_SALT).dumps(
        {"cid": consultant_id, "gen": int(generation)})


def read_session_claims(
    token: str, secret_key: str, max_age: int = SESSION_MAX_AGE_SECONDS
) -> Optional[Tuple[str, int]]:
    """Return ``(consultant_id, generation)`` from a valid, unexpired token, else ``None``."""
    if not token:
        return None
    try:
        data = URLSafeTimedSerializer(secret_key, salt=_SALT).loads(token, max_age=max_age)
    except BadSignature:  # includes SignatureExpired
        return None
    if not isinstance(data, dict):
        return None
    cid, gen = data.get("cid"), data.get("gen", 0)
    if not isinstance(cid, str) or not isinstance(gen, int) or isinstance(gen, bool) or gen < 0:
        return None
    return cid, gen


def read_session_token(
    token: str, secret_key: str, max_age: int = SESSION_MAX_AGE_SECONDS
) -> Optional[str]:
    """Return the consultant id in a valid, unexpired token, else ``None`` (generation unchecked)."""
    claims = read_session_claims(token, secret_key, max_age)
    return claims[0] if claims else None
