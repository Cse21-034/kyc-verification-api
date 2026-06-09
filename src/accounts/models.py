from datetime import datetime
from typing import Optional
from uuid import UUID
from pydantic import BaseModel, ConfigDict, EmailStr
from src.entities.account import AccountStatus, AccountPlan


class AccountCreate(BaseModel):
    name: str
    country: Optional[str] = None


class AccountResponse(BaseModel):
    id: UUID
    name: str
    country: Optional[str] = None
    status: AccountStatus
    plan: AccountPlan
    trial_ends_at: Optional[datetime] = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class AccountSignupRequest(BaseModel):
    account_name: str
    country: Optional[str] = None
    email: EmailStr
    first_name: str
    last_name: str
    password: str


class AccountSignupResponse(BaseModel):
    account: AccountResponse
    user_id: UUID
    email: str
