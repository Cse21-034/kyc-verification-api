"""
Verification service — orchestrates the session → upload → submit → result flow.
All processing runs inline (synchronous); no queues or workers.
"""

import hashlib
import logging
import os
import secrets
import tempfile
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional, Tuple
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy.orm import Session

from src.entities.account import Account
from src.entities.audit_log import AuditLog
from src.entities.verification import Verification
from src.entities.verification_session import SessionStatus, VerificationSession
from src.exceptions import (
    SessionAlreadySubmittedError,
    SessionExpiredError,
    SessionNotReadyError,
    VerificationNotFoundError,
    VerificationSessionNotFoundError,
)
from src.infrastructure.face_match import get_face_match_service
from src.infrastructure.file_storage import get_storage_service
from src.infrastructure.ocr import get_ocr_service
from src.verification.decision import decide

logger = logging.getLogger(__name__)

# Session TTL (minutes) — override via SESSION_TTL_MINUTES env var
_SESSION_TTL_MINUTES = int(os.getenv("SESSION_TTL_MINUTES", "15"))

# Image retention after session expiry (days) — override via KYC_IMAGE_RETENTION_DAYS
_IMAGE_RETENTION_DAYS = int(os.getenv("KYC_IMAGE_RETENTION_DAYS", "30"))

# Upload size limit (bytes)
_MAX_IMAGE_BYTES = 10 * 1024 * 1024  # 10 MB

_ALLOWED_CONTENT_TYPES = {"image/jpeg", "image/png", "image/jpg", "image/webp"}
_ALLOWED_EXTENSIONS    = {".jpg", ".jpeg", ".png", ".webp"}


# ------------------------------------------------------------------ #
# Session lifecycle                                                    #
# ------------------------------------------------------------------ #

def create_session(db: Session, account: Account) -> Tuple[VerificationSession, str]:
    """
    Create a new VerificationSession for account.
    Returns (session, raw_token).  The raw token is returned to the caller
    once — only its sha256 hash is persisted.
    """
    raw_token  = secrets.token_urlsafe(32)
    token_hash = _sha256(raw_token)

    session = VerificationSession(
        id=uuid4(),
        account_id=account.id,
        token_hash=token_hash,
        expires_at=datetime.utcnow() + timedelta(minutes=_SESSION_TTL_MINUTES),
    )
    db.add(session)
    db.commit()
    db.refresh(session)
    logger.info(f"Created session {session.id} for account {account.id}")
    return session, raw_token


def _lookup_open_session(db: Session, account: Account, raw_token: str) -> VerificationSession:
    """
    Resolve a raw token to an open, non-expired session scoped to account.
    Raises a descriptive HTTP error on any mismatch.
    """
    token_hash = _sha256(raw_token)
    session = (
        db.query(VerificationSession)
        .filter(
            VerificationSession.token_hash == token_hash,
            VerificationSession.account_id == account.id,
        )
        .first()
    )
    if not session:
        raise VerificationSessionNotFoundError()

    if session.status == SessionStatus.submitted:
        raise SessionAlreadySubmittedError()

    if session.status == SessionStatus.expired or datetime.utcnow() > session.expires_at:
        session.status = SessionStatus.expired
        db.commit()
        raise SessionExpiredError()

    return session


# ------------------------------------------------------------------ #
# File uploads                                                         #
# ------------------------------------------------------------------ #

def upload_document(
    db: Session,
    account: Account,
    raw_token: str,
    file_bytes: bytes,
    filename: str,
    content_type: Optional[str],
    doc_type: Optional[str],
    is_test_mode: bool,
) -> VerificationSession:
    """Store (or record, in test mode) the uploaded ID document."""
    session = _lookup_open_session(db, account, raw_token)
    _validate_image_upload(file_bytes, filename, content_type)

    if is_test_mode:
        # Test mode: record filename only — no bytes hit disk
        session.document_filename = filename
        session.doc_type = doc_type
    else:
        storage = get_storage_service()
        path, _ = storage.save_image(file_bytes, filename, f"kyc/{account.id}")
        session.document_path     = path
        session.document_filename = filename
        session.doc_type          = doc_type
        _set_file_expiry(session)

    db.commit()
    db.refresh(session)
    logger.info(f"Document uploaded for session {session.id} (test={is_test_mode})")
    return session


def upload_selfie(
    db: Session,
    account: Account,
    raw_token: str,
    file_bytes: bytes,
    filename: str,
    content_type: Optional[str],
    is_test_mode: bool,
) -> VerificationSession:
    """Store (or record, in test mode) the uploaded selfie."""
    session = _lookup_open_session(db, account, raw_token)
    _validate_image_upload(file_bytes, filename, content_type)

    if is_test_mode:
        session.selfie_filename = filename
    else:
        storage = get_storage_service()
        path, _ = storage.save_image(file_bytes, filename, f"kyc/{account.id}")
        session.selfie_path     = path
        session.selfie_filename = filename
        _set_file_expiry(session)

    db.commit()
    db.refresh(session)
    logger.info(f"Selfie uploaded for session {session.id} (test={is_test_mode})")
    return session


# ------------------------------------------------------------------ #
# Submit                                                               #
# ------------------------------------------------------------------ #

def submit(
    db: Session,
    account: Account,
    raw_token: str,
    is_test_mode: bool,
) -> Verification:
    """
    Run OCR → face-match → decision inline, persist the Verification row,
    mark session submitted, write AuditLog.  Returns the Verification row —
    the caller serialises via VerificationResponse (single source of truth).
    """
    session = _lookup_open_session(db, account, raw_token)

    if not session.document_filename:
        raise SessionNotReadyError("Document has not been uploaded yet")
    if not session.selfie_filename:
        raise SessionNotReadyError("Selfie has not been uploaded yet")

    # Test-mode hint is driven by the document filename
    test_hint = session.document_filename

    # ── OCR ─────────────────────────────────────────────────────────
    ocr_svc = get_ocr_service()
    if is_test_mode:
        ocr_result = ocr_svc.process("", session.doc_type, True, test_hint)
    else:
        if not session.document_path:
            raise SessionNotReadyError("Document path missing in live mode")
        storage    = get_storage_service()
        doc_abs    = str(storage.get_image_path(session.document_path))
        ocr_result = ocr_svc.process(doc_abs, session.doc_type, False)

    # ── Face match ──────────────────────────────────────────────────
    face_svc = get_face_match_service()
    if is_test_mode:
        face_result = face_svc.compare("", "", True, test_hint)
    else:
        if not session.selfie_path:
            raise SessionNotReadyError("Selfie path missing in live mode")
        storage      = get_storage_service()
        selfie_abs   = str(storage.get_image_path(session.selfie_path))
        doc_abs      = str(storage.get_image_path(session.document_path))
        face_result  = face_svc.compare(selfie_abs, doc_abs, False)

    # ── Decision ────────────────────────────────────────────────────
    decision, reason_codes = decide(ocr_result, face_result)

    # ── Persist Verification row (single source of truth) ───────────
    verification = Verification(
        id=uuid4(),
        session_id=session.id,
        account_id=account.id,
        doc_type=ocr_result.doc_type_guess or session.doc_type,
        country=ocr_result.country,
        ocr_result={
            "raw_text":      ocr_result.raw_text,
            "fields":        ocr_result.fields,
            "confidence":    ocr_result.confidence,
            "mrz_valid":     ocr_result.mrz_valid,
            "doc_type_guess": ocr_result.doc_type_guess,
        },
        face_score=face_result.score,
        decision=decision,
        reason_codes=reason_codes,
    )
    db.add(verification)

    # Mark session submitted (token now single-use exhausted)
    session.status = SessionStatus.submitted

    # AuditLog
    _write_audit(db, account.id, str(account.id), "verification.submitted", {
        "session_id":    str(session.id),
        "verification_id": str(verification.id),
        "decision":      decision.value,
        "reason_codes":  reason_codes,
        "test_mode":     is_test_mode,
    })

    # *** POST-WRITE HOOK POINT ***
    # After db.commit() a webhook sender can be triggered here:
    #   webhook_sender.enqueue(verification_id=verification.id)
    # The Verification row is the authoritative record; the webhook
    # payload should be built by reading it, not from local variables.

    db.commit()
    db.refresh(verification)
    logger.info(
        f"Submitted session {session.id} → verification {verification.id} "
        f"decision={decision.value} test={is_test_mode}"
    )
    return verification


# ------------------------------------------------------------------ #
# Retrieval (polling path)                                             #
# ------------------------------------------------------------------ #

def get_verification(db: Session, account_id: UUID, verification_id: UUID) -> Verification:
    """Return the Verification row, scoped to account."""
    v = (
        db.query(Verification)
        .filter(
            Verification.id == verification_id,
            Verification.account_id == account_id,
        )
        .first()
    )
    if not v:
        raise VerificationNotFoundError(verification_id)
    return v


# ------------------------------------------------------------------ #
# Private helpers                                                      #
# ------------------------------------------------------------------ #

def _sha256(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def _validate_image_upload(file_bytes: bytes, filename: str, content_type: Optional[str]) -> None:
    if len(file_bytes) > _MAX_IMAGE_BYTES:
        raise HTTPException(
            status_code=413,
            detail=f"File exceeds {_MAX_IMAGE_BYTES // 1024 // 1024} MB limit",
        )
    ct = (content_type or "").lower().split(";")[0].strip()
    ext = Path(filename or "").suffix.lower()
    if ct not in _ALLOWED_CONTENT_TYPES and ext not in _ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=422,
            detail=f"Unsupported file type '{content_type or ext}'. Allowed: JPEG, PNG, WebP.",
        )


def _set_file_expiry(session: VerificationSession) -> None:
    """Set files_expire_at on first live-mode upload if not already set."""
    if session.files_expire_at is None:
        session.files_expire_at = datetime.utcnow() + timedelta(days=_IMAGE_RETENTION_DAYS)


def _write_audit(db: Session, account_id: UUID, actor: str, action: str, metadata: dict) -> None:
    db.add(AuditLog(id=uuid4(), account_id=account_id, actor=actor,
                    action=action, metadata=metadata))
