from sqlalchemy import Column, String, DateTime, Enum
from sqlalchemy.dialects.postgresql import UUID
import uuid
import enum
from datetime import datetime
from ..database.core import Base


class AccountStatus(enum.Enum):
    active = "active"
    suspended = "suspended"
    closed = "closed"


class AccountPlan(enum.Enum):
    trial = "trial"
    starter = "starter"
    growth = "growth"
    enterprise = "enterprise"


class Account(Base):
    __tablename__ = "accounts"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name = Column(String, nullable=False)
    country = Column(String, nullable=True)
    status = Column(Enum(AccountStatus), nullable=False, default=AccountStatus.active)
    trial_ends_at = Column(DateTime, nullable=True)
    plan = Column(Enum(AccountPlan), nullable=False, default=AccountPlan.trial)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)

    def __repr__(self):
        return f"<Account(name='{self.name}', plan='{self.plan}', status='{self.status}')>"
