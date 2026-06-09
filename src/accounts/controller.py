from uuid import uuid4
from fastapi import APIRouter, status
from ..database.core import DbSession
from . import models, service
from ..auth.service import get_password_hash
from ..entities.user import User

router = APIRouter(
    prefix="/api/accounts",
    tags=["Accounts"],
)


@router.post("/signup", response_model=models.AccountSignupResponse, status_code=status.HTTP_201_CREATED)
def signup(db: DbSession, body: models.AccountSignupRequest):
    """Create a new Account and its first admin User in one transaction."""
    account = service.create_account(db, name=body.account_name, country=body.country)

    user = User(
        id=uuid4(),
        email=body.email,
        first_name=body.first_name,
        last_name=body.last_name,
        password_hash=get_password_hash(body.password),
        account_id=account.id,
    )
    db.add(user)
    db.commit()
    db.refresh(account)
    db.refresh(user)

    return models.AccountSignupResponse(
        account=models.AccountResponse.model_validate(account),
        user_id=user.id,
        email=user.email,
    )
