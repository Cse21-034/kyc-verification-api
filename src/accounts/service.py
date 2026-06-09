from datetime import datetime, timedelta
from typing import Annotated
from uuid import UUID, uuid4
from fastapi import Depends, HTTPException
from sqlalchemy.orm import Session
from src.entities.account import Account
from src.entities.user import User
from src.database.core import DbSession
from src.auth.service import CurrentUser
from src.exceptions import AccountNotFoundError, AccountCreationError
import logging


def create_account(db: Session, name: str, country: str | None = None) -> Account:
    try:
        account = Account(
            id=uuid4(),
            name=name,
            country=country,
            # 150 days ≈ 5 months; avoids a dateutil dependency
            trial_ends_at=datetime.utcnow() + timedelta(days=150),
        )
        db.add(account)
        db.flush()  # get the id without committing — caller commits
        logging.info(f"Created account '{name}' id={account.id}")
        return account
    except Exception as e:
        logging.error(f"Failed to create account '{name}': {e}")
        raise AccountCreationError(str(e))


def get_account_by_id(db: Session, account_id: UUID) -> Account:
    account = db.query(Account).filter(Account.id == account_id).first()
    if not account:
        logging.warning(f"Account {account_id} not found")
        raise AccountNotFoundError(account_id)
    return account


def get_current_account(current_user: CurrentUser, db: DbSession) -> Account:
    """FastAPI dependency: resolve Account from the JWT-authenticated user."""
    user = db.query(User).filter(User.id == current_user.get_uuid()).first()
    if not user or not user.account_id:
        raise HTTPException(status_code=403, detail="No account is associated with this user")
    return get_account_by_id(db, user.account_id)


CurrentAccount = Annotated[Account, Depends(get_current_account)]
