from sqlalchemy import Column, String, DateTime, Enum, ForeignKey
from sqlalchemy.dialects.postgresql import UUID
import uuid
import enum
from datetime import datetime
from ..database.core import Base


class ApiKeyMode(enum.Enum):
    live = "live"
    test = "test"


class ApiKeyStatus(enum.Enum):
    active = "active"
    revoked = "revoked"


class ApiKey(Base):
    __tablename__ = "api_keys"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    account_id = Column(UUID(as_uuid=True), ForeignKey("accounts.id"), nullable=False)
    public_key = Column(String, unique=True, nullable=False)
    secret_hash = Column(String, nullable=False)
    mode = Column(Enum(ApiKeyMode), nullable=False)
    status = Column(Enum(ApiKeyStatus), nullable=False, default=ApiKeyStatus.active)
    last_used_at = Column(DateTime, nullable=True)
    revoked_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)

    def __repr__(self):
        return f"<ApiKey(public_key='{self.public_key}', mode='{self.mode}', status='{self.status}')>"
