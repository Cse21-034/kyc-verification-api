from datetime import datetime
from typing import Any, Dict, List, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from src.entities.verification import VerificationDecision


# ------------------------------------------------------------------ #
# Session creation                                                     #
# ------------------------------------------------------------------ #

class SessionCreateResponse(BaseModel):
    session_id: UUID
    # Raw token returned ONCE at creation — never stored, never shown again.
    # The client must supply this token in subsequent upload / submit calls.
    session_token: str
    expires_at: datetime


# ------------------------------------------------------------------ #
# Upload acknowledgement (document + selfie share the same shape)     #
# ------------------------------------------------------------------ #

class UploadResponse(BaseModel):
    session_id: UUID
    message: str


# ------------------------------------------------------------------ #
# Verification result — SINGLE SOURCE OF TRUTH                        #
#                                                                      #
# Both the submit response and the GET /v1/verifications/{id} endpoint#
# serialise FROM the Verification ORM row via this model.             #
# A future webhook sender reads the same row.                          #
# ------------------------------------------------------------------ #

class VerificationResponse(BaseModel):
    id: UUID
    session_id: UUID
    account_id: UUID
    doc_type: Optional[str] = None
    country: Optional[str] = None
    ocr_result: Optional[Dict[str, Any]] = None
    face_score: Optional[float] = None
    decision: Optional[VerificationDecision] = None
    reason_codes: Optional[List[str]] = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)
