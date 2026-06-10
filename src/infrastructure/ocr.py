"""
OCR Service for KYC document verification.

Tries pytesseract (Tesseract OCR) for real inference.
Falls back to deterministic mock if Tesseract is not installed on the system
OR if is_test_mode is True.

MRZ parsing uses a self-contained regex + checksum implementation so that
passporteye is not required (add passporteye to requirements and swap in
_parse_mrz_passporteye() if you want a battle-tested library instead).

Singleton: get_ocr_service() — mirrors the ai_inference.py pattern.
"""

import logging
import os
import re
from dataclasses import dataclass, field
from typing import Optional, Dict, Any

logger = logging.getLogger(__name__)


# ------------------------------------------------------------------ #
# Result dataclass                                                     #
# ------------------------------------------------------------------ #

@dataclass
class OcrResult:
    raw_text: str
    fields: Dict[str, Any]       # name, doc_number, date_of_birth, expiry_date, country …
    mrz_valid: Optional[bool]    # None = MRZ not attempted; True/False = attempted
    confidence: float            # 0.0 – 1.0
    doc_type_guess: Optional[str]
    country: Optional[str]


# ------------------------------------------------------------------ #
# Service                                                              #
# ------------------------------------------------------------------ #

class OcrService:
    """
    Document OCR service with placeholder-fallback + singleton pattern
    (mirrors MalariaInferenceService in ai_inference.py).
    """

    def __init__(self):
        self.use_mock = False
        self._pytesseract = None
        self._load()

    def _load(self):
        try:
            import pytesseract
            # Verify the Tesseract binary is actually reachable
            pytesseract.get_tesseract_version()
            self._pytesseract = pytesseract
            logger.info("OcrService: pytesseract loaded OK")
        except Exception as exc:
            logger.warning(
                f"OcrService: pytesseract/Tesseract unavailable ({exc}), "
                "falling back to mock. Install Tesseract: "
                "https://github.com/tesseract-ocr/tesseract"
            )
            self.use_mock = True

    # ---------------------------------------------------------------- #
    # Public API                                                        #
    # ---------------------------------------------------------------- #

    def process(
        self,
        image_path: str,
        doc_type: Optional[str] = None,
        is_test_mode: bool = False,
        test_hint: str = "",
    ) -> OcrResult:
        """
        Extract text and structured fields from a document image.

        Args:
            image_path:   Absolute path to the document image.
            doc_type:     Caller hint ("passport" | "national_id" | "drivers_licence").
            is_test_mode: When True, returns a deterministic mock — no inference runs.
            test_hint:    String (e.g. original filename) used to select mock scenario.
        """
        if is_test_mode or self.use_mock:
            return self._mock_result(test_hint, doc_type)
        return self._real_ocr(image_path, doc_type)

    # ---------------------------------------------------------------- #
    # Real implementation                                               #
    # ---------------------------------------------------------------- #

    def _real_ocr(self, image_path: str, doc_type: Optional[str]) -> OcrResult:
        try:
            from PIL import Image
            img = Image.open(image_path).convert("RGB")

            # Per-word confidence data for averaging
            data = self._pytesseract.image_to_data(
                img, output_type=self._pytesseract.Output.DICT, lang="eng"
            )
            confs = [int(c) for c in data["conf"] if str(c).lstrip("-").isdigit() and int(c) >= 0]
            avg_conf = (sum(confs) / len(confs) / 100.0) if confs else 0.0

            raw_text = self._pytesseract.image_to_string(img, lang="eng")

            fields: Dict[str, Any] = {}
            mrz_valid: Optional[bool] = None
            doc_guess = doc_type

            if doc_type == "passport" or self._looks_like_passport(raw_text):
                mrz_fields, mrz_valid = self._parse_mrz(raw_text)
                fields.update(mrz_fields)
                doc_guess = "passport"
            else:
                fields = self._extract_fields_heuristic(raw_text)

            return OcrResult(
                raw_text=raw_text,
                fields=fields,
                mrz_valid=mrz_valid,
                confidence=round(avg_conf, 3),
                doc_type_guess=doc_guess,
                country=fields.get("country"),
            )
        except Exception as exc:
            logger.error(f"OcrService._real_ocr failed: {exc}")
            # Return zero-confidence result so the decision engine flags review
            return OcrResult(
                raw_text="", fields={}, mrz_valid=None,
                confidence=0.0, doc_type_guess=doc_type, country=None,
            )

    # ---------------------------------------------------------------- #
    # MRZ parsing — self-contained TD3 (passport) implementation       #
    # Swap _parse_mrz() body with passporteye if desired.              #
    # ---------------------------------------------------------------- #

    @staticmethod
    def _looks_like_passport(raw_text: str) -> bool:
        lines = [l.strip() for l in raw_text.splitlines() if len(l.strip()) == 44]
        return len(lines) >= 2

    @staticmethod
    def _mrz_checksum(s: str) -> int:
        """TD3 MRZ checksum: weights 7,3,1 repeating; A=10 … Z=35; '<'=0."""
        weights = [7, 3, 1]
        total = 0
        for i, ch in enumerate(s):
            if ch.isdigit():
                val = int(ch)
            elif ch.isalpha():
                val = ord(ch.upper()) - 55  # A→10
            else:
                val = 0  # '<' filler
            total += val * weights[i % 3]
        return total % 10

    @staticmethod
    def _mrz_date(s: str) -> Optional[str]:
        """YYMMDD → YYYY-MM-DD (yy < 50 → 2000s, else 1900s)."""
        try:
            yy, mm, dd = int(s[0:2]), int(s[2:4]), int(s[4:6])
            year = 2000 + yy if yy < 50 else 1900 + yy
            return f"{year}-{mm:02d}-{dd:02d}"
        except Exception:
            return None

    def _parse_mrz(self, raw_text: str):
        """
        Parse a TD3 passport MRZ from OCR output.
        Returns (fields_dict, mrz_valid_bool).
        """
        # Match lines of exactly 44 uppercase/digit/'<' chars
        lines = [
            l.strip() for l in raw_text.splitlines()
            if re.match(r"^[A-Z0-9<]{44}$", l.strip())
        ]
        if len(lines) < 2:
            return {}, False

        line1, line2 = lines[0], lines[1]
        try:
            country = line1[2:5].replace("<", "")
            names_raw = line1[5:44]
            name_parts = names_raw.split("<<", 1)
            last_name = name_parts[0].replace("<", " ").strip()
            first_name = name_parts[1].replace("<", " ").strip() if len(name_parts) > 1 else ""
            name = f"{first_name} {last_name}".strip()

            doc_number   = line2[0:9].replace("<", "")
            doc_check    = int(line2[9])
            nationality  = line2[10:13].replace("<", "")
            dob_raw      = line2[13:19]
            dob_check    = int(line2[19])
            expiry_raw   = line2[21:27]
            expiry_check = int(line2[27])

            checks_ok = (
                self._mrz_checksum(line2[0:9]) == doc_check
                and self._mrz_checksum(dob_raw) == dob_check
                and self._mrz_checksum(expiry_raw) == expiry_check
            )
            fields = {
                "name":          name,
                "doc_number":    doc_number,
                "nationality":   nationality,
                "date_of_birth": self._mrz_date(dob_raw),
                "expiry_date":   self._mrz_date(expiry_raw),
                "country":       nationality,
            }
            return fields, checks_ok
        except Exception as exc:
            logger.warning(f"MRZ parse error: {exc}")
            return {}, False

    @staticmethod
    def _extract_fields_heuristic(raw_text: str) -> Dict[str, Any]:
        """Rough field extraction for non-passport documents."""
        fields: Dict[str, Any] = {}
        for line in raw_text.splitlines():
            line = line.strip()
            if re.search(r"\b(name|surname|family\s+name)\b", line, re.I):
                parts = re.split(r"[:]\s*", line, 1)
                if len(parts) > 1 and parts[1]:
                    fields["name"] = parts[1].strip()
            if re.search(r"\b(doc|id|licence|license|card)\s*(no|number|#|num)\b", line, re.I):
                m = re.search(r"([A-Z0-9]{6,20})", line)
                if m:
                    fields["doc_number"] = m.group(1)
            if re.search(r"\b(dob|date of birth|born)\b", line, re.I):
                m = re.search(r"(\d{1,2}[/\-]\d{1,2}[/\-]\d{2,4}|\d{4}-\d{2}-\d{2})", line)
                if m:
                    fields["date_of_birth"] = m.group(1)
            if re.search(r"\b(expiry|expires|valid until|exp)\b", line, re.I):
                m = re.search(r"(\d{1,2}[/\-]\d{1,2}[/\-]\d{2,4}|\d{4}-\d{2}-\d{2})", line)
                if m:
                    fields["expiry_date"] = m.group(1)
        return fields

    # ---------------------------------------------------------------- #
    # Deterministic mock (test mode or library unavailable)            #
    # ---------------------------------------------------------------- #

    def _mock_result(self, hint: str, doc_type: Optional[str]) -> OcrResult:
        hint_up = hint.upper()
        if "APPROVE" in hint_up:
            return OcrResult(
                raw_text="MOCK OCR — APPROVE",
                fields={
                    "name": "Jane Approve",
                    "doc_number": "X1234567",
                    "date_of_birth": "1990-01-15",
                    "expiry_date": "2030-06-01",
                    "country": "ZA",
                },
                mrz_valid=(True if doc_type == "passport" else None),
                confidence=0.95,
                doc_type_guess=doc_type or "national_id",
                country="ZA",
            )
        if "REJECT" in hint_up:
            return OcrResult(
                raw_text="MOCK OCR — REJECT",
                fields={
                    "name": "John Reject",
                    "doc_number": "Y9876543",
                    "date_of_birth": "1985-03-22",
                    "expiry_date": "2019-01-01",   # expired → will trigger rejected
                },
                mrz_valid=(False if doc_type == "passport" else None),
                confidence=0.90,
                doc_type_guess=doc_type or "national_id",
                country=None,
            )
        # REVIEW / anything else
        return OcrResult(
            raw_text="MOCK OCR — REVIEW",
            fields={"name": "Sam Review"},          # missing doc_number → review
            mrz_valid=None,
            confidence=0.45,                        # below OCR_CONFIDENCE_THRESHOLD
            doc_type_guess=doc_type or "national_id",
            country=None,
        )


# ------------------------------------------------------------------ #
# Singleton — mirrors get_inference_service()                         #
# ------------------------------------------------------------------ #

_ocr_service: Optional[OcrService] = None


def get_ocr_service() -> OcrService:
    """Get or create the singleton OcrService instance."""
    global _ocr_service
    if _ocr_service is None:
        _ocr_service = OcrService()
    return _ocr_service
