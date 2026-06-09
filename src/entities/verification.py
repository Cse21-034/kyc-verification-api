from sqlalchemy import Column, String, DateTime, Enum, Float, ForeignKey, JSON
from sqlalchemy.dialects.postgresql import UUID
import uuid
import enum
from datetime import datetime
from ..database.core import Base


class VerificationDecision(enum.Enum):
    approved = "approved"
    rejected = "rejected"
    review = "review"


class Verification(Base):
    __tablename__ = "verifications"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    session_id = Column(UUID(as_uuid=True), ForeignKey("verification_sessions.id"), nullable=False)
    account_id = Column(UUID(as_uuid=True), ForeignKey("accounts.id"), nullable=False)
    doc_type = Column(String, nullable=True)
    country = Column(String, nullable=True)
    ocr_result = Column(JSON, nullable=True)
    face_score = Column(Float, nullable=True)
    decision = Column(Enum(VerificationDecision), nullable=True)
    reason_codes = Column(JSON, nullable=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)

    def __repr__(self):
        return f"<Verification(id='{self.id}', decision='{self.decision}')>"
