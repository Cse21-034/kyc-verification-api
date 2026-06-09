"""
API-key authentication dependency (parallel to CurrentUser JWT path).

Signing protocol
----------------
The server stores secret_hash = sha256(raw_secret).hexdigest().
Both sides derive the same 32-byte HMAC key:

  signing_key = hashlib.sha256(raw_secret.encode()).digest()

This means the server can verify signatures without ever persisting the raw
secret: bytes.fromhex(secret_hash) == signing_key.

Required request headers
-------------------------
X-Api-Key   : the public key  (pk_live_... / pk_test_...)
X-Timestamp : Unix timestamp string, must be within 5 minutes of server time
X-Signature : hex(HMAC-SHA256(raw_request_body, signing_key))
"""

import hashlib
import hmac
import time
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Header, Request
from sqlalchemy.orm import Session

from ..database.core import get_db, DbSession
from ..entities.account import Account
from ..entities.api_key import ApiKey, ApiKeyStatus
from ..exceptions import ApiKeyInvalidError, ApiKeySignatureError

_TIMESTAMP_TOLERANCE_SECONDS = 300  # 5 minutes — replay-protection window


@dataclass
class ApiKeyContext:
    account: Account
    is_test_mode: bool  # thread through for Phase 1+ branching; no logic here yet


async def get_api_key_context(
    request: Request,
    db: DbSession,
    x_api_key: str = Header(..., alias="X-Api-Key"),
    x_timestamp: str = Header(..., alias="X-Timestamp"),
    x_signature: str = Header(..., alias="X-Signature"),
) -> ApiKeyContext:
    # 1. Look up the key
    key: ApiKey | None = (
        db.query(ApiKey)
        .filter(ApiKey.public_key == x_api_key, ApiKey.status == ApiKeyStatus.active)
        .first()
    )
    if not key:
        raise ApiKeyInvalidError()

    # 2. Replay-protection: reject if timestamp is stale
    try:
        ts = int(x_timestamp)
    except ValueError:
        raise ApiKeySignatureError("X-Timestamp must be a Unix timestamp integer")

    if abs(time.time() - ts) > _TIMESTAMP_TOLERANCE_SECONDS:
        raise ApiKeySignatureError("X-Timestamp is outside the 5-minute acceptance window")

    # 3. Verify HMAC-SHA256 signature
    #    signing_key = sha256(raw_secret).digest() == bytes.fromhex(secret_hash)
    body: bytes = await request.body()
    signing_key = bytes.fromhex(key.secret_hash)
    expected = hmac.new(signing_key, body, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, x_signature.lower()):
        raise ApiKeySignatureError()

    # 4. Update last_used_at (best-effort; don't let a flush error kill the request)
    from datetime import datetime
    key.last_used_at = datetime.utcnow()
    try:
        db.commit()
    except Exception:
        db.rollback()

    # 5. Load the owning account
    account: Account | None = db.query(Account).filter(Account.id == key.account_id).first()
    if not account:
        raise ApiKeyInvalidError("Account associated with this key no longer exists")

    from ..entities.api_key import ApiKeyMode
    return ApiKeyContext(
        account=account,
        is_test_mode=(key.mode == ApiKeyMode.test),
    )


ApiKeyAuth = Annotated[ApiKeyContext, Depends(get_api_key_context)]
