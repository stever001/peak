"""Consultant password management, recovery, activation, account status and sessions (Phase 236).

docs/PHASE236_CONSULTANT_PASSWORD_MANAGEMENT_RECOVERY.md is the record. Everything here writes
insert-only rows (``peak.db.models`` Phase 236 section); nothing updates ``consultants`` or any
other row, so the runtime credential needs no new privilege.

**Two independent dimensions.**

- *Account status* (``consultant_account_status_changes``): ``pending_activation``, ``active``,
  ``suspended``, ``disabled``. No row means ``active``. Only the Admin lifecycle actions and a
  completed activation change it; password recovery never does.
- *Recovery state* (``consultant_recovery_requests`` plus at most one
  ``consultant_recovery_outcomes`` row each): a request is ``pending`` until it ends ``completed``,
  ``expired``, ``revoked`` or ``failed``. A request past ``expires_at`` is expired whether or not the
  ``expired`` row has been written yet.

**Guarantees.** Tokens are 256-bit random values; only a purpose-bound SHA-256 digest is stored,
so a reset token can never be read as an activation token or vice versa. The unique
``recovery_request_id`` on outcomes makes redemption single-use even under concurrency, and the
outcome, the new credential, the session revocation and the audit events commit in one
transaction or not at all. Per-consultant ``sequence_number`` columns are unique, so of two
concurrent issuances, password changes or revocations exactly one wins. Eligibility is checked
when a token is redeemed, not only when it is issued.

Every public function takes an explicit ``session_factory`` (tests use temporary SQLite) and an
optional ``now`` (naive UTC). Nothing returns, logs or records a token, password or hash.
"""

from __future__ import annotations

import hashlib
import re
import secrets
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from typing import Optional

from .delivery import DeliveryError, activation_message, reset_message
from .service import (
    AccountError,
    MAX_PASSWORD_LENGTH,
    _hasher,
    _public,
    _validate_name,
    _validate_password,
    normalize_email,
    ROLES,
)

RESET_TOKEN_TTL = timedelta(minutes=60)
ACTIVATION_TOKEN_TTL = timedelta(hours=72)
#: Recovery messages (self-service and Admin together) per consultant per rolling hour.
MAX_RECOVERY_ISSUES_PER_HOUR = 3
#: Web paths a link opens. Fixed: a link never carries a redirect target. The token travels in
#: the fragment, which browsers never send to a server, so it stays out of access logs.
RESET_PATH = "/reset-password"
ACTIVATION_PATH = "/activate"
_TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]{32,128}$")

PENDING = "pending"
#: Public link-refusal codes. They describe the link, never the account.
LINK_ERRORS = ("invalid_link", "expired_link", "revoked_link", "used_link")


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _new_id(prefix: str) -> str:
    return f"{prefix}_{secrets.token_hex(12)}"


def _token_digest(token_type: str, token: str) -> str:
    return hashlib.sha256(f"peak-{token_type}:{token}".encode()).hexdigest()


def _models():
    from peak.db import models

    return models


# --------------------------------------------------------------------------- derived state


def _next_seq(session, model, consultant_id: str) -> int:
    from sqlalchemy import func, select

    current = session.scalar(select(func.max(model.sequence_number))
                             .where(model.consultant_id == consultant_id))
    return (current or 0) + 1


def _latest(session, model, consultant_id: str):
    from sqlalchemy import select

    return session.scalar(select(model).where(model.consultant_id == consultant_id)
                          .order_by(model.sequence_number.desc()).limit(1))


def account_status(session, consultant_id: str) -> str:
    """The consultant's current account status (``active`` when no status row exists)."""
    row = _latest(session, _models().ConsultantAccountStatusChange, consultant_id)
    return row.account_status if row is not None else "active"


def session_generation(session, consultant_id: str) -> int:
    row = _latest(session, _models().ConsultantSessionRevocation, consultant_id)
    return row.sequence_number if row is not None else 0


def _current_hash(session, consultant) -> str:
    row = _latest(session, _models().ConsultantCredential, consultant.id)
    return row.password_hash if row is not None else consultant.password_hash


def _verify(password_hash: str, password: str) -> bool:
    from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

    try:
        return _hasher.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def _outcome(session, request_id: str):
    from sqlalchemy import select

    m = _models()
    return session.scalar(select(m.ConsultantRecoveryOutcome)
                          .where(m.ConsultantRecoveryOutcome.recovery_request_id == request_id))


def request_state(session, request, now: datetime) -> str:
    """``pending``, or the terminal state (``expired`` once past ``expires_at``, even unrecorded)."""
    outcome = _outcome(session, request.id)
    if outcome is not None:
        return outcome.outcome_state
    return "expired" if now >= request.expires_at else PENDING


# --------------------------------------------------------------------------- record writers


def _event(session, now, event_type, *, consultant_id=None, actor_type="system", actor_id=None,
           detail=None, request_id=None, correlation_id) -> None:
    session.add(_models().ConsultantAccountEvent(
        id=_new_id("cae"), consultant_id=consultant_id, event_type=event_type, detail_type=detail,
        actor_type=actor_type, actor_consultant_id=actor_id, recovery_request_id=request_id,
        correlation_id=correlation_id, created_at=now))


def _end_request(session, now, request, state, outcome_type, *, actor_type, actor_id,
                 correlation_id) -> None:
    m = _models()
    session.add(m.ConsultantRecoveryOutcome(
        id=_new_id("cro"), recovery_request_id=request.id, consultant_id=request.consultant_id,
        outcome_state=state, outcome_type=outcome_type, actor_type=actor_type,
        actor_consultant_id=actor_id, created_at=now))
    event = {"completed": "token_redeemed", "expired": "token_expired",
             "revoked": "token_revoked", "failed": "recovery_failed"}[state]
    _event(session, now, event, consultant_id=request.consultant_id, actor_type=actor_type,
           actor_id=actor_id, detail=outcome_type, request_id=request.id,
           correlation_id=correlation_id)


def _end_open_requests(session, now, consultant_id, outcome_type, *, actor_type, actor_id,
                       correlation_id, token_type=None) -> int:
    """End every request without an outcome: ``expired`` if past expiry, else ``revoked``."""
    from sqlalchemy import select

    m = _models()
    query = select(m.ConsultantRecoveryRequest).where(
        m.ConsultantRecoveryRequest.consultant_id == consultant_id)
    if token_type is not None:
        query = query.where(m.ConsultantRecoveryRequest.token_type == token_type)
    ended = 0
    for request in session.scalars(query.order_by(m.ConsultantRecoveryRequest.sequence_number)):
        if _outcome(session, request.id) is not None:
            continue
        if now >= request.expires_at:
            _end_request(session, now, request, "expired", "expired", actor_type="system",
                         actor_id=None, correlation_id=correlation_id)
        else:
            _end_request(session, now, request, "revoked", outcome_type, actor_type=actor_type,
                         actor_id=actor_id, correlation_id=correlation_id)
            ended += 1
    return ended


def _revoke_sessions(session, now, consultant_id, revocation_type, *, actor_type, actor_id,
                     correlation_id) -> int:
    generation = _next_seq(session, _models().ConsultantSessionRevocation, consultant_id)
    session.add(_models().ConsultantSessionRevocation(
        id=_new_id("csr"), consultant_id=consultant_id, sequence_number=generation,
        revocation_type=revocation_type, actor_type=actor_type, actor_consultant_id=actor_id,
        created_at=now))
    _event(session, now, "sessions_revoked", consultant_id=consultant_id, actor_type=actor_type,
           actor_id=actor_id, detail=revocation_type, correlation_id=correlation_id)
    return generation


def _add_credential(session, now, consultant_id, password_hash, source_type, *, actor_type,
                    actor_id, request_id=None) -> None:
    m = _models()
    session.add(m.ConsultantCredential(
        id=_new_id("ccr"), consultant_id=consultant_id,
        sequence_number=_next_seq(session, m.ConsultantCredential, consultant_id),
        password_hash=password_hash, source_type=source_type, recovery_request_id=request_id,
        actor_type=actor_type, actor_consultant_id=actor_id, created_at=now))


def _set_status(session, now, consultant_id, status, change_type, *, actor_type, actor_id,
                correlation_id) -> None:
    m = _models()
    session.add(m.ConsultantAccountStatusChange(
        id=_new_id("cas"), consultant_id=consultant_id,
        sequence_number=_next_seq(session, m.ConsultantAccountStatusChange, consultant_id),
        account_status=status, change_type=change_type, actor_type=actor_type,
        actor_consultant_id=actor_id, created_at=now))
    _event(session, now, "account_status_changed", consultant_id=consultant_id,
           actor_type=actor_type, actor_id=actor_id, detail=status, correlation_id=correlation_id)


def _conflict() -> AccountError:
    return AccountError("conflict", "Another change was made at the same time. Try again.")


@contextmanager
def _atomic(session, error=None):
    """Run a write block and commit it; a lost unique-key race rolls back and raises ``error``.

    The race can surface at any autoflush inside the block (on MySQL, at the INSERT itself), not
    only at commit, so the whole block is covered. Nothing in the block is kept on failure.
    """
    from sqlalchemy.exc import IntegrityError

    try:
        yield
        session.commit()
    except IntegrityError:
        session.rollback()
        raise (error or _conflict()) from None


def _commit(session) -> None:
    with _atomic(session):
        pass


def _check_new_password(new_password, confirm_password) -> str:
    if new_password != confirm_password:
        raise AccountError("password_mismatch", "The new passwords do not match.")
    return _validate_password(new_password)


def _correlation() -> str:
    return _new_id("op")


def record_event(session_factory, event_type, *, consultant_id=None, actor_type="system",
                 actor_id=None, detail=None, request_id=None, correlation_id=None,
                 now=None) -> None:
    """Record one audit event in its own transaction (used for refusals that write nothing else)."""
    with session_factory() as session:
        _event(session, now or utcnow(), event_type, consultant_id=consultant_id,
               actor_type=actor_type, actor_id=actor_id, detail=detail, request_id=request_id,
               correlation_id=correlation_id or _correlation())
        session.commit()


# --------------------------------------------------------------------------- authentication


def verify_sign_in(session_factory, email: str, password: str) -> Optional[dict]:
    """The consultant for a correct email/password pair on an **active** account, else ``None``.

    The same Argon2 verification runs for an unknown email, a wrong password and an ineligible
    account, so the result and timing do not distinguish them.
    """
    from sqlalchemy import select

    from .service import _DUMMY_HASH

    m = _models()
    try:
        email = normalize_email(email)
    except AccountError:
        return None
    if not isinstance(password, str) or len(password) > MAX_PASSWORD_LENGTH:
        return None
    with session_factory() as session:
        row = session.scalar(select(m.Consultant).where(m.Consultant.email == email))
        ok = _verify(_current_hash(session, row) if row is not None else _DUMMY_HASH, password)
        if row is None or not ok or account_status(session, row.id) != "active":
            return None
        result = _public(row)
        result["session_generation"] = session_generation(session, row.id)
        return result


def resolve_session(session_factory, consultant_id: str, generation: int) -> Optional[dict]:
    """The consultant a session token names, if the account is active and the generation current."""
    m = _models()
    with session_factory() as session:
        row = session.get(m.Consultant, consultant_id)
        if row is None or account_status(session, row.id) != "active":
            return None
        if session_generation(session, row.id) != generation:
            return None
        return _public(row)


# --------------------------------------------------------------------------- password change


def change_password(session_factory, consultant_id: str, current_password: str,
                    new_password: str, confirm_password: str, *, now=None) -> int:
    """Replace a signed-in consultant's password. Returns the new session generation.

    Verifies the current password, appends the new credential, ends any pending recovery request
    and revokes every session (the caller re-issues one for the current browser under the new
    generation), all in one transaction.
    """
    now = now or utcnow()
    correlation = _correlation()
    m = _models()
    if not isinstance(current_password, str) or len(current_password) > MAX_PASSWORD_LENGTH:
        current_password = ""
    new_password = _check_new_password(new_password, confirm_password)
    with session_factory() as session:
        row = session.get(m.Consultant, consultant_id)
        if row is None or account_status(session, row.id) != "active":
            raise AccountError("account_ineligible", "This account cannot change its password.")
        current_hash = _current_hash(session, row)
        if not _verify(current_hash, current_password):
            _event(session, now, "password_change_refused", consultant_id=row.id,
                   actor_type="self_service", actor_id=row.id, detail="wrong_current_password",
                   correlation_id=correlation)
            session.commit()
            raise AccountError("incorrect_current_password", "The current password is incorrect.")
        if _verify(current_hash, new_password):
            raise AccountError("password_unchanged",
                               "Choose a new password that differs from the current one.")
        new_hash = _hasher.hash(new_password)
        with _atomic(session):
            _add_credential(session, now, row.id, new_hash, "password_change",
                            actor_type="self_service", actor_id=row.id)
            _event(session, now, "password_changed", consultant_id=row.id,
                   actor_type="self_service", actor_id=row.id, detail="password_change",
                   correlation_id=correlation)
            _end_open_requests(session, now, row.id, "password_changed",
                               actor_type="self_service", actor_id=row.id,
                               correlation_id=correlation)
            generation = _revoke_sessions(session, now, row.id, "password_changed",
                                          actor_type="self_service", actor_id=row.id,
                                          correlation_id=correlation)
        return generation


# --------------------------------------------------------------------------- issuing tokens


def _issue(session_factory, consultant_id, token_type, *, initiator_type, initiator_id,
           delivery, web_base_url, now, correlation, events=()) -> dict:
    """Issue one token and deliver it. Nothing is recorded as issued unless delivery succeeded.

    In one transaction: end the consultant's open requests (``superseded``), add the new request
    and its events, flush (so a lost race fails here, before any message is sent), deliver, then
    commit. A delivery failure rolls the whole issuance back, so any earlier pending link stays
    valid, and is recorded separately as a retryable ``delivery_failed`` event. Raises
    ``DeliveryError`` or ``AccountError('conflict')``.
    """
    from sqlalchemy.exc import IntegrityError

    m = _models()
    ttl = RESET_TOKEN_TTL if token_type == "password_reset" else ACTIVATION_TOKEN_TTL
    token = secrets.token_urlsafe(32)
    with session_factory() as session:
        row = session.get(m.Consultant, consultant_id)
        if not web_base_url or not getattr(delivery, "configured", True):
            session.rollback()
            record_event(session_factory, "delivery_failed", consultant_id=consultant_id,
                         actor_type=initiator_type, actor_id=initiator_id, detail="not_configured",
                         correlation_id=correlation, now=now)
            raise DeliveryError("not_configured")
        try:
            _end_open_requests(session, now, consultant_id, "superseded",
                               actor_type=initiator_type, actor_id=initiator_id,
                               correlation_id=correlation)
            request = m.ConsultantRecoveryRequest(
                id=_new_id("crq"), consultant_id=consultant_id,
                sequence_number=_next_seq(session, m.ConsultantRecoveryRequest, consultant_id),
                token_type=token_type, token_digest=_token_digest(token_type, token),
                initiator_type=initiator_type, initiator_consultant_id=initiator_id,
                expires_at=now + ttl, created_at=now)
            session.add(request)
            for event_type in events:
                _event(session, now, event_type, consultant_id=consultant_id,
                       actor_type=initiator_type, actor_id=initiator_id, detail=token_type,
                       request_id=request.id, correlation_id=correlation)
            _event(session, now, "token_issued", consultant_id=consultant_id,
                   actor_type=initiator_type, actor_id=initiator_id, detail=token_type,
                   request_id=request.id, correlation_id=correlation)
            session.flush()  # a lost race fails here, before any message is sent
        except IntegrityError:
            session.rollback()
            raise AccountError("conflict", "Another request was made at the same time.") from None
        if token_type == "password_reset":
            message = reset_message(row.email, row.name, f"{web_base_url}{RESET_PATH}#token={token}",
                                    int(ttl.total_seconds() // 60))
        else:
            message = activation_message(row.email, row.name,
                                         f"{web_base_url}{ACTIVATION_PATH}#token={token}",
                                         int(ttl.total_seconds() // 3600))
        del token
        try:
            delivery.deliver(message)
        except DeliveryError as exc:
            session.rollback()
            record_event(session_factory, "delivery_failed", consultant_id=consultant_id,
                         actor_type=initiator_type, actor_id=initiator_id, detail=exc.code,
                         correlation_id=correlation, now=now)
            raise
        except Exception:  # an unexpected delivery error is still only a failed send
            session.rollback()
            record_event(session_factory, "delivery_failed", consultant_id=consultant_id,
                         actor_type=initiator_type, actor_id=initiator_id, detail="send_failed",
                         correlation_id=correlation, now=now)
            raise DeliveryError("send_failed") from None
        expires_at = request.expires_at
        _commit(session)
        return {"token_type": token_type, "expires_at": expires_at}


def _recent_issues(session, consultant_id, now) -> int:
    from sqlalchemy import func, select

    m = _models()
    return session.scalar(select(func.count()).select_from(m.ConsultantRecoveryRequest).where(
        m.ConsultantRecoveryRequest.consultant_id == consultant_id,
        m.ConsultantRecoveryRequest.created_at > now - timedelta(hours=1))) or 0


def request_password_reset(session_factory, email: str, *, delivery, web_base_url: str,
                           now=None) -> str:
    """Self-service "Forgot password?". Returns an internal result code the API never exposes.

    ``issued`` only for an active account under the hourly limit; otherwise ``unmatched``,
    ``invalid_email``, ``ineligible``, ``throttled``, ``delivery_failed`` or ``conflict``.
    """
    from sqlalchemy import select

    now = now or utcnow()
    correlation = _correlation()
    m = _models()
    try:
        email = normalize_email(email)
    except AccountError:
        return "invalid_email"
    with session_factory() as session:
        row = session.scalar(select(m.Consultant).where(m.Consultant.email == email))
        if row is None:
            _event(session, now, "recovery_request_unmatched", actor_type="self_service",
                   correlation_id=correlation)
            session.commit()
            return "unmatched"
        status = account_status(session, row.id)
        refusal = (status if status != "active"
                   else "throttled" if _recent_issues(session, row.id, now)
                   >= MAX_RECOVERY_ISSUES_PER_HOUR else None)
        if refusal is not None:
            _event(session, now, "recovery_request_refused", consultant_id=row.id,
                   actor_type="self_service", detail=refusal, correlation_id=correlation)
            session.commit()
            return "throttled" if refusal == "throttled" else "ineligible"
        consultant_id = row.id
    try:
        _issue(session_factory, consultant_id, "password_reset", initiator_type="self_service",
               initiator_id=None, delivery=delivery, web_base_url=web_base_url, now=now,
               correlation=correlation, events=("recovery_requested",))
    except DeliveryError:
        return "delivery_failed"
    except AccountError:
        return "conflict"
    return "issued"


def _admin_target(session, admin_id, consultant_id):
    m = _models()
    row = session.get(m.Consultant, consultant_id)
    if row is None:
        raise AccountError("not_found", "No such consultant.")
    return row


def _deliver_admin(session_factory, consultant_id, token_type, admin_id, delivery, web_base_url,
                   now, correlation, events):
    try:
        return _issue(session_factory, consultant_id, token_type, initiator_type="admin",
                      initiator_id=admin_id, delivery=delivery, web_base_url=web_base_url,
                      now=now, correlation=correlation, events=events)
    except DeliveryError as exc:
        message = ("Email delivery is not configured for Peak yet, so no link was sent."
                   if exc.code == "not_configured"
                   else "The email could not be sent. No link was issued; try again.")
        raise AccountError("delivery_failed", message) from None


def admin_send_password_reset(session_factory, admin_id: str, consultant_id: str, *, delivery,
                              web_base_url: str, now=None) -> dict:
    """Email an active consultant a one-time reset link. The Admin never sees or sets a password."""
    now = now or utcnow()
    correlation = _correlation()
    with session_factory() as session:
        _admin_target(session, admin_id, consultant_id)
        status = account_status(session, consultant_id)
        if status == "pending_activation":
            raise AccountError("use_activation", "This account is not activated yet. Resend its "
                               "activation invitation instead.")
        if status != "active":
            raise AccountError("account_ineligible",
                               f"A password reset cannot be sent to a {status} account.")
        if _recent_issues(session, consultant_id, now) >= MAX_RECOVERY_ISSUES_PER_HOUR:
            raise AccountError("too_many_requests", "Three links were already sent in the last "
                               "hour. Try again later.")
    return _deliver_admin(session_factory, consultant_id, "password_reset", admin_id, delivery,
                          web_base_url, now, correlation, ("admin_recovery_initiated",))


def invite_consultant(session_factory, admin_id: str, *, name: str, email: str, role: str,
                      delivery, web_base_url: str, now=None) -> dict:
    """Create a ``pending_activation`` account and email its activation link.

    The account (with an unusable placeholder hash: no one knows a password for it) and its status
    commit first. The invitation is then issued; if delivery fails, the account stays pending and
    the result says so, and the Admin can resend.
    """
    from sqlalchemy import select
    from sqlalchemy.exc import IntegrityError

    now = now or utcnow()
    correlation = _correlation()
    m = _models()
    name = _validate_name(name)
    email = normalize_email(email)
    if role not in ROLES:
        raise AccountError("invalid_role", "Role must be admin or consultant.")
    with session_factory() as session:
        if session.scalar(select(m.Consultant.id).where(m.Consultant.email == email)) is not None:
            raise AccountError("email_taken", "A consultant with that email already exists.")
        row = m.Consultant(id=_new_id("cons"), name=name, email=email,
                           password_hash=_hasher.hash(secrets.token_urlsafe(32)), role=role)
        session.add(row)
        try:
            session.flush()
        except IntegrityError:
            session.rollback()
            raise AccountError("email_taken", "A consultant with that email already exists.") \
                from None
        _set_status(session, now, row.id, "pending_activation", "invited", actor_type="admin",
                    actor_id=admin_id, correlation_id=correlation)
        _commit(session)
        consultant = _public(row)
    try:
        _deliver_admin(session_factory, consultant["id"], "activation", admin_id, delivery,
                       web_base_url, now, correlation, ("activation_invited",))
        invitation = "sent"
    except AccountError:
        invitation = "delivery_failed"
    return {"consultant": {**consultant, "account_status": "pending_activation"},
            "invitation": invitation}


def resend_invitation(session_factory, admin_id: str, consultant_id: str, *, delivery,
                      web_base_url: str, now=None) -> dict:
    now = now or utcnow()
    with session_factory() as session:
        _admin_target(session, admin_id, consultant_id)
        if account_status(session, consultant_id) != "pending_activation":
            raise AccountError("not_pending", "Only an account awaiting activation can be "
                               "re-invited.")
        if _recent_issues(session, consultant_id, now) >= MAX_RECOVERY_ISSUES_PER_HOUR:
            raise AccountError("too_many_requests", "Three links were already sent in the last "
                               "hour. Try again later.")
    return _deliver_admin(session_factory, consultant_id, "activation", admin_id, delivery,
                          web_base_url, now, _correlation(), ("activation_invited",))


# --------------------------------------------------------------------------- redeeming tokens


def _find_request(session, token_type: str, token: str):
    from sqlalchemy import select

    m = _models()
    if not isinstance(token, str) or not _TOKEN_RE.match(token):
        return None
    row = session.scalar(select(m.ConsultantRecoveryRequest).where(
        m.ConsultantRecoveryRequest.token_digest == _token_digest(token_type, token)))
    return row if row is not None and row.token_type == token_type else None


_STATE_ERRORS = {
    "completed": ("used_link", "This link has already been used."),
    "expired": ("expired_link", "This link has expired."),
    "revoked": ("revoked_link", "This link was cancelled or replaced by a newer one."),
    "failed": ("invalid_link", "This link is no longer valid."),
}
_INVALID = ("invalid_link", "This link is not valid.")
_INELIGIBLE = ("invalid_link", "This link is no longer valid.")


def _link_error(code_message) -> AccountError:
    return AccountError(*code_message)


def _usable_request(session, token_type, token, now, correlation):
    """The pending request a token names, else raise a link error (recording a lazy expiry)."""
    request = _find_request(session, token_type, token)
    if request is None:
        raise _link_error(_INVALID)
    state = request_state(session, request, now)
    if state == "expired" and _outcome(session, request.id) is None:
        _end_request(session, now, request, "expired", "expired", actor_type="system",
                     actor_id=None, correlation_id=correlation)
        _commit(session)
    if state != PENDING:
        raise _link_error(_STATE_ERRORS[state])
    return request


def _eligibility_failure(session, request) -> Optional[tuple]:
    """``(state, outcome_type)`` that ends a request whose account can no longer use it, or None."""
    status = account_status(session, request.consultant_id)
    if request.token_type == "password_reset":
        return None if status == "active" else ("revoked", "account_ineligible")
    if status == "pending_activation":
        return None
    if status in ("suspended", "disabled"):
        return ("revoked", "account_ineligible")
    return ("failed", "not_applicable")  # already active: activation can never complete


def inspect_link(session_factory, token_type: str, token: str, *, now=None) -> dict:
    """Whether a link can still be used, without consuming it. Raises a link error if not."""
    now = now or utcnow()
    correlation = _correlation()
    m = _models()
    with session_factory() as session:
        request = _usable_request(session, token_type, token, now, correlation)
        failure = _eligibility_failure(session, request)
        if failure is not None:
            _end_request(session, now, request, *failure, actor_type="system", actor_id=None,
                         correlation_id=correlation)
            _commit(session)
            raise _link_error(_INELIGIBLE)
        consultant = session.get(m.Consultant, request.consultant_id)
        return {"token_type": token_type, "email": consultant.email,
                "expires_at": request.expires_at}


def redeem_link(session_factory, token_type: str, token: str, new_password: str,
                confirm_password: str, *, now=None) -> dict:
    """Set a password from a reset or activation link: single use, all-or-nothing.

    Checks the link, then the new password (a refused password does not use up the link), then
    eligibility *now*. One transaction then writes the ``completed`` outcome, the new credential,
    the session revocation (reset) or the ``active`` status (activation), and the audit events.
    A concurrent redemption loses on the unique outcome key and changes nothing.
    """
    from sqlalchemy.exc import IntegrityError

    now = now or utcnow()
    correlation = _correlation()
    with session_factory() as session:
        request = _usable_request(session, token_type, token, now, correlation)
        request_id, consultant_id = request.id, request.consultant_id
    new_password = _check_new_password(new_password, confirm_password)
    new_hash = _hasher.hash(new_password)
    used = _link_error(_STATE_ERRORS["completed"])
    with session_factory() as session:
        request = _usable_request(session, token_type, token, now, correlation)
        if request.id != request_id:  # pragma: no cover - digests are unique
            raise _link_error(_INVALID)
        failure = _eligibility_failure(session, request)
        if failure is not None:
            with _atomic(session, used):
                _end_request(session, now, request, *failure, actor_type="system",
                             actor_id=None, correlation_id=correlation)
            raise _link_error(_INELIGIBLE)
        # One transaction. The unique outcome key makes a concurrent redemption lose at the claim
        # ("used_link"); a race lost later (a simultaneous password change) is a "conflict".
        with _atomic(session):
            try:
                _end_request(session, now, request, "completed", "redeemed",
                             actor_type="self_service", actor_id=consultant_id,
                             correlation_id=correlation)
                session.flush()  # claim the request first
            except IntegrityError:
                session.rollback()
                raise used from None
            source = "password_reset" if token_type == "password_reset" else "activation"
            _add_credential(session, now, consultant_id, new_hash, source,
                            actor_type="self_service", actor_id=consultant_id,
                            request_id=request_id)
            _event(session, now, "password_changed", consultant_id=consultant_id,
                   actor_type="self_service", actor_id=consultant_id, detail=source,
                   request_id=request_id, correlation_id=correlation)
            if token_type == "password_reset":
                _revoke_sessions(session, now, consultant_id, "password_reset",
                                 actor_type="self_service", actor_id=consultant_id,
                                 correlation_id=correlation)
            else:
                _set_status(session, now, consultant_id, "active", "activation_completed",
                            actor_type="self_service", actor_id=consultant_id,
                            correlation_id=correlation)
                _event(session, now, "activation_completed", consultant_id=consultant_id,
                       actor_type="self_service", actor_id=consultant_id,
                       request_id=request_id, correlation_id=correlation)
    return {"token_type": token_type, "result": "completed"}


# --------------------------------------------------------------------------- Admin controls


def admin_revoke_sessions(session_factory, admin_id: str, consultant_id: str, *, now=None) -> dict:
    now = now or utcnow()
    with session_factory() as session:
        _admin_target(session, admin_id, consultant_id)
        generation = _revoke_sessions(session, now, consultant_id, "admin_revoked",
                                      actor_type="admin", actor_id=admin_id,
                                      correlation_id=_correlation())
        _commit(session)
    return {"result": "sessions_revoked", "session_generation": generation}


def admin_revoke_recovery(session_factory, admin_id: str, consultant_id: str, *, now=None) -> dict:
    """Cancel the consultant's pending reset or activation link, if any."""
    now = now or utcnow()
    with session_factory() as session:
        _admin_target(session, admin_id, consultant_id)
        with _atomic(session):
            ended = _end_open_requests(session, now, consultant_id, "admin_revoked",
                                       actor_type="admin", actor_id=admin_id,
                                       correlation_id=_correlation())
    if not ended:
        raise AccountError("no_pending_link", "There is no pending link to cancel.")
    return {"result": "link_revoked"}


_STATUS_ACTIONS = {
    # action: (allowed from, change type, session revocation type)
    "suspend": (("active",), "admin_suspended", "account_suspended"),
    "disable": (("active", "suspended", "pending_activation"), "admin_disabled",
                "account_disabled"),
    "reinstate": (("suspended", "disabled"), "admin_reinstated", None),
}


def _was_ever_active(session, consultant_id) -> bool:
    """False only for an invited account that never completed activation.

    A legacy or bootstrapped account was never invited, so it has an established credential even
    if its only status row is ``suspended``.
    """
    from sqlalchemy import select

    m = _models()
    changes = set(session.scalars(select(m.ConsultantAccountStatusChange.change_type).where(
        m.ConsultantAccountStatusChange.consultant_id == consultant_id)))
    return "invited" not in changes or "activation_completed" in changes


def admin_set_account_status(session_factory, admin_id: str, consultant_id: str, action: str, *,
                             now=None) -> dict:
    """Suspend, disable or reinstate an account (the authorized account-lifecycle workflow).

    Suspending or disabling ends any pending link and revokes every session. Reinstating returns
    an account to ``active`` only if it was active before; a never-activated account returns to
    ``pending_activation`` and still needs its activation link. No Admin may change their own
    status, and the last active Admin cannot be suspended or disabled.
    """
    from sqlalchemy import select

    now = now or utcnow()
    correlation = _correlation()
    m = _models()
    if action not in _STATUS_ACTIONS:
        raise AccountError("invalid_action", "Unknown account action.")
    allowed, change_type, revocation = _STATUS_ACTIONS[action]
    if consultant_id == admin_id:
        raise AccountError("own_account", "You cannot change the status of your own account.")
    with session_factory() as session:
        row = _admin_target(session, admin_id, consultant_id)
        status = account_status(session, consultant_id)
        if status not in allowed:
            raise AccountError("invalid_transition", f"A {status} account cannot be {action}d.")
        if action in ("suspend", "disable") and row.role == "admin" and status == "active":
            admins = list(session.scalars(select(m.Consultant.id)
                                          .where(m.Consultant.role == "admin")))
            if sum(1 for a in admins if account_status(session, a) == "active") <= 1:
                raise AccountError("last_admin", "The last active Admin cannot be suspended or "
                                   "disabled.")
        if action == "reinstate":
            target = "active" if _was_ever_active(session, consultant_id) else "pending_activation"
        else:
            target = "suspended" if action == "suspend" else "disabled"
        with _atomic(session):
            _set_status(session, now, consultant_id, target, change_type, actor_type="admin",
                        actor_id=admin_id, correlation_id=correlation)
            if revocation is not None:
                _end_open_requests(session, now, consultant_id, "account_ineligible",
                                   actor_type="admin", actor_id=admin_id,
                                   correlation_id=correlation)
                _revoke_sessions(session, now, consultant_id, revocation, actor_type="admin",
                                 actor_id=admin_id, correlation_id=correlation)
    return {"result": "status_changed", "account_status": target}


# --------------------------------------------------------------------------- operator tool


def operator_set_password(session, consultant_id: str, password_hash: str, *, now=None) -> None:
    """Break-glass credential replacement by a migration-credential tool, in the caller's session.

    Appends the credential, ends any pending link and revokes every session. It never changes
    account status. The caller commits.
    """
    now = now or utcnow()
    correlation = _correlation()
    _add_credential(session, now, consultant_id, password_hash, "operator_reset",
                    actor_type="operator", actor_id=None)
    _event(session, now, "operator_password_reset", consultant_id=consultant_id,
           actor_type="operator", correlation_id=correlation)
    _end_open_requests(session, now, consultant_id, "operator_reset", actor_type="operator",
                       actor_id=None, correlation_id=correlation)
    _revoke_sessions(session, now, consultant_id, "operator_reset", actor_type="operator",
                     actor_id=None, correlation_id=correlation)


# --------------------------------------------------------------------------- Admin views


def recovery_label(token_type: Optional[str], state: Optional[str]) -> str:
    """The specification's label: ``NONE``, ``RESET_PENDING`` … ``ACTIVATION_COMPLETED`` …"""
    if token_type is None:
        return "NONE"
    prefix = "RESET" if token_type == "password_reset" else "ACTIVATION"
    return f"{prefix}_{state.upper()}"


def consultant_overview(session_factory, *, now=None) -> list:
    """Every consultant with status and nonsecret recovery and credential facts (Admin only)."""
    from sqlalchemy import select

    now = now or utcnow()
    m = _models()
    with session_factory() as session:
        result = []
        for row in session.scalars(select(m.Consultant).order_by(m.Consultant.name,
                                                                 m.Consultant.email)):
            latest = _latest(session, m.ConsultantRecoveryRequest, row.id)
            state = request_state(session, latest, now) if latest is not None else None
            credential = _latest(session, m.ConsultantCredential, row.id)
            result.append({
                **_public(row),
                "account_status": account_status(session, row.id),
                "recovery": None if latest is None else {
                    "token_type": latest.token_type, "state": state,
                    "label": recovery_label(latest.token_type, state),
                    "initiator_type": latest.initiator_type,
                    "created_at": latest.created_at.isoformat(),
                    "expires_at": latest.expires_at.isoformat(),
                },
                "password_changed_at": (credential.created_at.isoformat()
                                        if credential is not None else None),
            })
        return result


def account_events(session_factory, consultant_id: str, limit: int = 50) -> list:
    from sqlalchemy import select

    m = _models()
    with session_factory() as session:
        rows = session.scalars(select(m.ConsultantAccountEvent)
                               .where(m.ConsultantAccountEvent.consultant_id == consultant_id)
                               .order_by(m.ConsultantAccountEvent.created_at.desc())
                               .limit(limit))
        return [{"event_type": r.event_type, "detail_type": r.detail_type,
                 "actor_type": r.actor_type, "actor_consultant_id": r.actor_consultant_id,
                 "recovery_request_id": r.recovery_request_id,
                 "correlation_id": r.correlation_id, "created_at": r.created_at.isoformat()}
                for r in rows]
