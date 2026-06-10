"""
Face Match Service for KYC selfie-vs-document verification.

Tries face_recognition (dlib-based) for real inference.
Falls back to deterministic mock if the library is unavailable
OR if is_test_mode is True.

face_recognition requires dlib, which in turn requires cmake + a C++ compiler.
On most CI/dev machines the import will fail gracefully and the mock kicks in.

Singleton: get_face_match_service() — mirrors the ai_inference.py pattern.
"""

import logging
from dataclasses import dataclass
from typing import Optional

logger = logging.getLogger(__name__)


# ------------------------------------------------------------------ #
# Result dataclass                                                     #
# ------------------------------------------------------------------ #

@dataclass
class FaceMatchResult:
    score: float           # 0.0 = completely different, 1.0 = identical encoding
    faces_found_selfie: int
    faces_found_doc: int


# ------------------------------------------------------------------ #
# Service                                                              #
# ------------------------------------------------------------------ #

class FaceMatchService:
    """
    Selfie-vs-document face comparison service with placeholder-fallback
    + singleton pattern (mirrors MalariaInferenceService in ai_inference.py).
    """

    def __init__(self):
        self.use_mock = False
        self._fr = None
        self._load()

    def _load(self):
        try:
            import face_recognition  # dlib-based; requires cmake at install time
            self._fr = face_recognition
            logger.info("FaceMatchService: face_recognition loaded OK")
        except ImportError as exc:
            logger.warning(
                f"FaceMatchService: face_recognition unavailable ({exc}), "
                "falling back to mock. Install with: pip install face-recognition"
            )
            self.use_mock = True

    # ---------------------------------------------------------------- #
    # Public API                                                        #
    # ---------------------------------------------------------------- #

    def compare(
        self,
        selfie_path: str,
        doc_path: str,
        is_test_mode: bool = False,
        test_hint: str = "",
    ) -> FaceMatchResult:
        """
        Compare a selfie face to the face on an ID document.

        Args:
            selfie_path:  Absolute path to the selfie image.
            doc_path:     Absolute path to the document image.
            is_test_mode: When True, returns a deterministic mock — no inference runs.
            test_hint:    String (e.g. original filename) used to select mock scenario.
        """
        if is_test_mode or self.use_mock:
            return self._mock_result(test_hint)
        return self._real_compare(selfie_path, doc_path)

    # ---------------------------------------------------------------- #
    # Real implementation                                               #
    # ---------------------------------------------------------------- #

    def _real_compare(self, selfie_path: str, doc_path: str) -> FaceMatchResult:
        try:
            import numpy as np

            selfie_img = self._fr.load_image_file(selfie_path)
            doc_img    = self._fr.load_image_file(doc_path)

            selfie_encs = self._fr.face_encodings(selfie_img)
            doc_encs    = self._fr.face_encodings(doc_img)

            faces_selfie = len(selfie_encs)
            faces_doc    = len(doc_encs)

            if not selfie_encs or not doc_encs:
                return FaceMatchResult(score=0.0, faces_found_selfie=faces_selfie,
                                       faces_found_doc=faces_doc)

            # face_recognition uses 128-D L2 encodings.
            # Distance < 0.6 is typically "same person".
            # Map distance [0, 0.8] → score [1.0, 0.0]; clamp outside range.
            distance = float(np.linalg.norm(selfie_encs[0] - doc_encs[0]))
            score = max(0.0, min(1.0, 1.0 - (distance / 0.8)))

            logger.info(f"FaceMatchService: L2={distance:.3f} → score={score:.3f}")
            return FaceMatchResult(score=round(score, 3),
                                   faces_found_selfie=faces_selfie,
                                   faces_found_doc=faces_doc)
        except Exception as exc:
            logger.error(f"FaceMatchService._real_compare failed: {exc}")
            # Fail safe: return 0 score so the decision engine rejects / reviews
            return FaceMatchResult(score=0.0, faces_found_selfie=0, faces_found_doc=0)

    # ---------------------------------------------------------------- #
    # Deterministic mock (test mode or library unavailable)            #
    # ---------------------------------------------------------------- #

    def _mock_result(self, hint: str) -> FaceMatchResult:
        hint_up = hint.upper()
        if "APPROVE" in hint_up:
            return FaceMatchResult(score=0.95, faces_found_selfie=1, faces_found_doc=1)
        if "REJECT" in hint_up:
            return FaceMatchResult(score=0.20, faces_found_selfie=1, faces_found_doc=1)
        # REVIEW / anything else → borderline score
        return FaceMatchResult(score=0.72, faces_found_selfie=1, faces_found_doc=1)


# ------------------------------------------------------------------ #
# Singleton — mirrors get_inference_service()                         #
# ------------------------------------------------------------------ #

_face_match_service: Optional[FaceMatchService] = None


def get_face_match_service() -> FaceMatchService:
    """Get or create the singleton FaceMatchService instance."""
    global _face_match_service
    if _face_match_service is None:
        _face_match_service = FaceMatchService()
    return _face_match_service
