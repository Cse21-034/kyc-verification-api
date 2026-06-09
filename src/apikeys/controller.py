from uuid import UUID
from typing import List
from fastapi import APIRouter, status

from ..database.core import DbSession
from ..accounts.service import CurrentAccount
from ..auth.apikey import ApiKeyAuth
from . import models, service
from ..entities.api_key import ApiKeyMode

router = APIRouter(
    prefix="/api/apikeys",
    tags=["API Keys"],
)

# ---------------------------------------------------------------------------
# JWT-protected key management endpoints
# ---------------------------------------------------------------------------

@router.post("/", response_model=models.ApiKeyCreateResponse, status_code=status.HTTP_201_CREATED)
def create_api_key(db: DbSession, body: models.ApiKeyCreateRequest, account: CurrentAccount):
    """Create a new API key. The secret is returned ONCE and never shown again."""
    return service.create_api_key(db, account, body.mode)


@router.get("/", response_model=List[models.ApiKeyListItem])
def list_api_keys(db: DbSession, account: CurrentAccount):
    """List all API keys for the account. Secrets are never included."""
    return service.list_api_keys(db, account)


@router.post("/{key_id}/revoke", response_model=models.ApiKeyRevokeResponse)
def revoke_api_key(db: DbSession, key_id: UUID, account: CurrentAccount):
    """Revoke an API key. This action is irreversible."""
    return service.revoke_api_key(db, account, key_id)


# ---------------------------------------------------------------------------
# TEMPORARY — smoke-test route for API-key + HMAC signing verification
# Remove or gate behind a feature flag before going to production.
# ---------------------------------------------------------------------------

v1_router = APIRouter(
    prefix="/v1",
    tags=["v1"],
)

@v1_router.get("/ping")
async def ping(ctx: ApiKeyAuth):
    """TEMPORARY: verify that API-key auth and HMAC signing work end-to-end."""
    from ..entities.api_key import ApiKeyMode
    return {
        "account": ctx.account.name,
        "mode": "test" if ctx.is_test_mode else "live",
    }
