"""
Decision engine for KYC verification.

Pure function: given OcrResult + FaceMatchResult → (decision, reason_codes[]).
No side effects, no DB, no I/O — safe to unit-test in isolation.
"""

from datetime import date, datetime
from typing import List, Optional, Tuple

from src.entities.verification import VerificationDecision
from src.infrastructure.face_match import FaceMatchResult
from src.infrastructure.ocr import OcrResult


# ------------------------------------------------------------------ #
# Thresholds                                                           #
# Tune via DECISION_* env vars in a later phase if needed.           #
# ------------------------------------------------------------------ #

# Face score strictly below this → outright rejected ("well below acceptable")
FACE_MATCH_REJECT_THRESHOLD = 0.60

# Face score at or above REJECT but below this → borderline → review
FACE_MATCH_REVIEW_THRESHOLD = 0.80

# OCR confidence below this → extraction too unreliable → review
OCR_CONFIDENCE_THRESHOLD = 0.60

# Minimum field keys required for an approved decision
REQUIRED_FIELDS: frozenset = frozenset({"name", "doc_number"})


# ------------------------------------------------------------------ #
# Public API                                                           #
# ------------------------------------------------------------------ #

def decide(
    ocr: OcrResult,
    face: FaceMatchResult,
) -> Tuple[VerificationDecision, List[str]]:
    """
    Decide a KYC outcome from OCR + face-match results.

    Returns:
        (decision, reason_codes) where reason_codes is a list of
        machine-readable strings — empty list on approval.

    Decision priority:
        1. rejected — hard failures that must not be approved under any threshold
        2. review   — soft flags requiring human review
        3. approved — all checks passed
    """
    # ── Hard rejections ─────────────────────────────────────────────
    reject_codes: List[str] = []

    if face.faces_found_selfie == 0:
        reject_codes.append("no_face_in_selfie")

    if face.faces_found_doc == 0:
        reject_codes.append("no_face_in_document")

    if face.score < FACE_MATCH_REJECT_THRESHOLD:
        reject_codes.append("face_score_low")

    # mrz_valid=False means checksum failed → document tampered or badly read
    if ocr.mrz_valid is False:
        reject_codes.append("mrz_checksum_invalid")

    if _is_expired(ocr.fields.get("expiry_date")):
        reject_codes.append("document_expired")

    if reject_codes:
        return VerificationDecision.rejected, reject_codes

    # ── Soft flags → review ─────────────────────────────────────────
    review_codes: List[str] = []

    if FACE_MATCH_REJECT_THRESHOLD <= face.score < FACE_MATCH_REVIEW_THRESHOLD:
        review_codes.append("face_score_borderline")

    if ocr.confidence < OCR_CONFIDENCE_THRESHOLD:
        review_codes.append("ocr_confidence_low")

    missing = REQUIRED_FIELDS - set(ocr.fields.keys())
    if missing:
        review_codes.append("missing_required_fields")

    if review_codes:
        return VerificationDecision.review, review_codes

    # ── Approved ────────────────────────────────────────────────────
    return VerificationDecision.approved, []


# ------------------------------------------------------------------ #
# Helpers                                                              #
# ------------------------------------------------------------------ #

def _is_expired(expiry_date: Optional[str]) -> bool:
    """
    Return True if the expiry_date string represents a date in the past.
    Tries multiple common date formats used by OCR and MRZ parsers.
    Returns False (not expired) when the value is absent or unparseable,
    so a missing expiry alone does not hard-reject.
    """
    if not expiry_date:
        return False
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%m/%d/%Y", "%d-%m-%Y", "%Y/%m/%d"):
        try:
            expiry = datetime.strptime(expiry_date, fmt).date()
            return expiry < date.today()
        except ValueError:
            continue
    return False
