import hashlib
import secrets
from datetime import datetime
from uuid import UUID, uuid4
from sqlalchemy.orm import Session
from typing import List

from src.entities.account import Account
from src.entities.api_key import ApiKey, ApiKeyMode, ApiKeyStatus
from src.entities.audit_log import AuditLog
from src.exceptions import ApiKeyNotFoundError
from . import models
import logging


def _sha256(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def create_api_key(db: Session, account: Account, mode: ApiKeyMode) -> models.ApiKeyCreateResponse:
    prefix = "live" if mode == ApiKeyMode.live else "test"
    public_key = f"pk_{prefix}_{secrets.token_urlsafe(24)}"
    raw_secret = f"sk_{prefix}_{secrets.token_urlsafe(32)}"

    key = ApiKey(
        id=uuid4(),
        account_id=account.id,
        public_key=public_key,
        # Store only the sha256 hash — the raw secret is returned once and never persisted
        secret_hash=_sha256(raw_secret),
        mode=mode,
        status=ApiKeyStatus.active,
    )
    db.add(key)

    _write_audit(db, account_id=account.id, actor=str(account.id), action="api_key.created",
                 metadata={"public_key": public_key, "mode": mode.value})

    db.commit()
    db.refresh(key)
    logging.info(f"Created API key {key.id} for account {account.id} mode={mode.value}")

    return models.ApiKeyCreateResponse(
        id=key.id,
        public_key=key.public_key,
        secret_key=raw_secret,
        mode=key.mode,
        status=key.status,
        created_at=key.created_at,
    )


def list_api_keys(db: Session, account: Account) -> List[models.ApiKeyListItem]:
    keys = db.query(ApiKey).filter(ApiKey.account_id == account.id).all()
    return [
        models.ApiKeyListItem(
            id=k.id,
            public_key=k.public_key,
            last4=k.public_key[-4:],
            mode=k.mode,
            status=k.status,
            last_used_at=k.last_used_at,
            created_at=k.created_at,
        )
        for k in keys
    ]


def revoke_api_key(db: Session, account: Account, key_id: UUID) -> models.ApiKeyRevokeResponse:
    key = db.query(ApiKey).filter(
        ApiKey.id == key_id,
        ApiKey.account_id == account.id,
    ).first()

    if not key:
        raise ApiKeyNotFoundError(key_id)

    key.status = ApiKeyStatus.revoked
    key.revoked_at = datetime.utcnow()

    _write_audit(db, account_id=account.id, actor=str(account.id), action="api_key.revoked",
                 metadata={"key_id": str(key_id), "public_key": key.public_key})

    db.commit()
    db.refresh(key)
    logging.info(f"Revoked API key {key_id} for account {account.id}")

    return models.ApiKeyRevokeResponse(
        id=key.id,
        status=key.status,
        revoked_at=key.revoked_at,
    )


def _write_audit(db: Session, account_id: UUID, actor: str, action: str, metadata: dict) -> None:
    log = AuditLog(id=uuid4(), account_id=account_id, actor=actor, action=action, metadata=metadata)
    db.add(log)
