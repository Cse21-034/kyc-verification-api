from datetime import datetime
from typing import Optional
from uuid import UUID
from pydantic import BaseModel, ConfigDict
from src.entities.api_key import ApiKeyMode, ApiKeyStatus


class ApiKeyCreateRequest(BaseModel):
    mode: ApiKeyMode


class ApiKeyCreateResponse(BaseModel):
    id: UUID
    public_key: str
    # Full secret returned ONCE at creation — never stored, never shown again
    secret_key: str
    mode: ApiKeyMode
    status: ApiKeyStatus
    created_at: datetime


class ApiKeyListItem(BaseModel):
    id: UUID
    public_key: str
    # Last 4 characters of public_key as a UI hint (e.g. "AbCd")
    last4: str
    mode: ApiKeyMode
    status: ApiKeyStatus
    last_used_at: Optional[datetime] = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ApiKeyRevokeResponse(BaseModel):
    id: UUID
    status: ApiKeyStatus
    revoked_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)
