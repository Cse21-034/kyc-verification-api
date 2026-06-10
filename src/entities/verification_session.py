from sqlalchemy import Column, String, DateTime, Enum, ForeignKey
from sqlalchemy.dialects.postgresql import UUID
import uuid
import enum
from datetime import datetime
from ..database.core import Base


class SessionStatus(enum.Enum):
    open = "open"
    submitted = "submitted"
    expired = "expired"


class VerificationSession(Base):
    __tablename__ = "verification_sessions"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    account_id = Column(UUID(as_uuid=True), ForeignKey("accounts.id"), nullable=False)
    status = Column(Enum(SessionStatus), nullable=False, default=SessionStatus.open)
    token_hash = Column(String, unique=True, nullable=False)
    expires_at = Column(DateTime, nullable=False)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)

    # ------------------------------------------------------------------
    # File-tracking columns (Phase 1)
    #
    # Stored inline on the session row (rather than a separate table) to
    # keep the submit path a single-table lookup.  Both paths (document
    # and selfie) are nullable so the session can be created before any
    # uploads happen.
    #
    # In test mode document_path / selfie_path remain NULL — only the
    # filenames are recorded so the submit handler knows which mock
    # scenario to return.
    # ------------------------------------------------------------------

    # Caller-supplied document type hint: "passport"|"national_id"|"drivers_licence"
    doc_type = Column(String, nullable=True)

    # Relative paths from the KYC storage root (set only in live mode)
    document_path = Column(String, nullable=True)
    selfie_path   = Column(String, nullable=True)

    # Original filenames — always recorded; used as the test-mode hint
    # (filename contains "APPROVE" / "REJECT" / "REVIEW")
    document_filename = Column(String, nullable=True)
    selfie_filename   = Column(String, nullable=True)

    # When the raw image files should be deleted (set on first upload).
    # Null until a file is stored.  The purge job uses this field.
    files_expire_at = Column(DateTime, nullable=True)

    def __repr__(self):
        return f"<VerificationSession(id='{self.id}', status='{self.status}')>"
