# Phase 1 Setup Guide — Verification Engine

## Prerequisites

Complete [SETUP_PHASE0.md](SETUP_PHASE0.md) first (env vars, migration, account + API key).

---

## 1. System dependencies (live mode only)

Live-mode OCR requires the Tesseract binary.  Test mode needs nothing extra.

```bash
# Ubuntu / Debian
sudo apt install -y tesseract-ocr

# macOS
brew install tesseract

# Windows — download the installer from:
# https://github.com/UB-Mannheim/tesseract/wiki
```

Face matching requires dlib (compiled at pip-install time):

```bash
# Ubuntu — install build deps first
sudo apt install -y cmake build-essential libopenblas-dev liblapack-dev

pip install face-recognition
```

Both services fall back to the deterministic mock automatically if their libraries
are not available, so **you can develop without either installed**.

---

## 2. Run the Phase 1 migration

```bash
alembic upgrade head
```

This applies migration `b5c73e2f8a19` — adds six nullable columns to
`verification_sessions`.  Expected output:

```
INFO  [alembic.runtime.migration] Running upgrade a3f82c91d470 -> b5c73e2f8a19, Phase 1 — add file-tracking columns to verification_sessions
```

---

## 3. Start the server

```bash
uvicorn src.main:app --reload
```

---

## 4. Full curl flow (test mode — no Tesseract or dlib needed)

All requests require HMAC-signed headers.  Use the signing snippet below or
adapt the one from SETUP_PHASE0.md.

### Signing helper (Python)

```python
import hashlib, hmac, time, requests

PUBLIC_KEY = "pk_test_..."   # from POST /api/apikeys/
SECRET_KEY = "sk_test_..."   # shown once at key creation

BASE = "http://localhost:8000"

def signed_request(method, path, json=None, files=None, data=None):
    """Issue a signed request.  Pass json= for JSON bodies, files= for multipart."""
    import json as _json
    if json is not None:
        body = _json.dumps(json).encode()
        content_type = "application/json"
    elif files or data:
        # For multipart we build the request first to get the actual body bytes
        req = requests.Request(method, BASE + path, files=files, data=data)
        prepared = req.prepare()
        body = prepared.body if isinstance(prepared.body, bytes) else (prepared.body or b"").encode()
        content_type = None  # let requests set it
    else:
        body = b""
        content_type = None

    ts = str(int(time.time()))
    signing_key = hashlib.sha256(SECRET_KEY.encode()).digest()
    sig = hmac.new(signing_key, body, hashlib.sha256).hexdigest()
    headers = {"X-Api-Key": PUBLIC_KEY, "X-Timestamp": ts, "X-Signature": sig}
    if content_type:
        headers["Content-Type"] = content_type

    if json is not None:
        return requests.request(method, BASE + path, headers=headers, data=body)
    return requests.request(method, BASE + path, headers=headers, files=files, data=data)
```

> **Note on multipart signing**: the HMAC covers the full multipart body
> (including boundary and file bytes).  The helper above rebuilds the body
> before signing so the signature always matches.

---

### Step-by-step

#### 4a. Create a verification session

```python
r = signed_request("POST", "/v1/verification-sessions", json={})
session = r.json()
print(session)
# {
#   "session_id": "...",
#   "session_token": "abc123...",   ← keep this; it's one-time
#   "expires_at": "2026-06-09T12:30:00"
# }
TOKEN = session["session_token"]
```

#### 4b. Upload the ID document (test mode — use a magic filename)

```python
# Name the file so it contains APPROVE, REJECT, or REVIEW
# to choose the deterministic mock outcome.
with open("APPROVE_id.jpg", "rb") as f:
    r = signed_request(
        "POST", f"/v1/sessions/{TOKEN}/documents",
        files={"image": ("APPROVE_id.jpg", f, "image/jpeg")},
        data={"doc_type": "national_id"},
    )
print(r.json())
# {"session_id": "...", "message": "Document uploaded successfully"}
```

#### 4c. Upload the selfie

```python
with open("selfie.jpg", "rb") as f:
    r = signed_request(
        "POST", f"/v1/sessions/{TOKEN}/selfie",
        files={"image": ("selfie.jpg", f, "image/jpeg")},
    )
print(r.json())
```

#### 4d. Submit — triggers OCR → face-match → decision

```python
r = signed_request("POST", f"/v1/sessions/{TOKEN}/submit", json={})
result = r.json()
print(result)
# {
#   "id": "...",
#   "session_id": "...",
#   "account_id": "...",
#   "doc_type": "national_id",
#   "country": "ZA",
#   "ocr_result": { "fields": {...}, "confidence": 0.95, ... },
#   "face_score": 0.95,
#   "decision": "approved",
#   "reason_codes": [],
#   "created_at": "..."
# }
VERIFICATION_ID = result["id"]
```

#### 4e. Poll the result (re-fetch by ID)

```python
r = signed_request("GET", f"/v1/verifications/{VERIFICATION_ID}", json={})
print(r.json())   # same VerificationResponse shape as submit
```

---

## 5. Test-mode magic filenames

| Filename contains | face_score | decision   | Notes                        |
|-------------------|-----------|------------|------------------------------|
| `APPROVE`         | 0.95      | approved   | All fields present, valid    |
| `REJECT`          | 0.20      | rejected   | Expired doc + low face score |
| `REVIEW` (or anything else) | 0.72 | review | Low OCR confidence + missing fields |

Case-insensitive.  Only the **document** filename is checked; the selfie name
is ignored for mock selection.

---

## 6. Retention / purge job

Raw image files are tracked with a `files_expire_at` timestamp on the session.
The default retention is 30 days (override with `KYC_IMAGE_RETENTION_DAYS`).

To run the purge manually:

```bash
# Preview what would be deleted (no changes)
python src/jobs/purge_images.py --dry-run

# Actually delete expired files
python src/jobs/purge_images.py
```

To schedule via cron:
```cron
# Run every night at 02:00
0 2 * * * cd /app && python -m src.jobs.purge_images >> /var/log/kyc_purge.log 2>&1
```

---

## 7. `/v1/ping` removal

The temporary smoke-test route `GET /v1/ping` has been removed in Phase 1.
Use `POST /v1/verification-sessions` to verify API-key signing instead.

---

## 8. Decision thresholds

Tunable constants in [src/verification/decision.py](src/verification/decision.py):

| Constant                    | Default | Meaning                                    |
|-----------------------------|---------|--------------------------------------------|
| `FACE_MATCH_REJECT_THRESHOLD` | 0.60  | Below → rejected outright                 |
| `FACE_MATCH_REVIEW_THRESHOLD` | 0.80  | Below REJECT..REVIEW range → needs review |
| `OCR_CONFIDENCE_THRESHOLD`    | 0.60  | Below → OCR too unreliable → review       |
| `REQUIRED_FIELDS`             | `{name, doc_number}` | Missing → review         |
