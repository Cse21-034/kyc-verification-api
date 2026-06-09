from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from .database.core import engine, Base
# Import all entities to register them with SQLAlchemy
from .entities.user import User
from .entities.clinic import Clinic
from .entities.patient import Patient
from .entities.test_result import TestResult
from .entities.account import Account
from .entities.api_key import ApiKey
from .entities.verification_session import VerificationSession
from .entities.verification import Verification
from .entities.audit_log import AuditLog
from .api import register_routes
from .app_logging import configure_logging, LogLevels
from .frontend.controller import router as frontend_router
from pathlib import Path
import os
from dotenv import load_dotenv

load_dotenv()

configure_logging(LogLevels.info)

app = FastAPI(
    title="introspect - Malaria Diagnostics API",
    description="API for malaria diagnostics and surveillance using AI-powered blood smear analysis",
    version="1.0.0"
)

_raw_origins = os.getenv("ALLOWED_ORIGINS", "")
_allowed_origins = [o.strip() for o in _raw_origins.split(",") if o.strip()] or ["*"]

app.add_middleware(
    CORSMiddleware,
    allow_origins=_allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

""" Create tables if they don't exist (for SQLite and local development) """
Base.metadata.create_all(bind=engine)

# Mount static files
static_dir = Path(__file__).parent / "frontend" / "static"
app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")

# Register API routes
register_routes(app)

# Register frontend routes (should be last to avoid conflicts)
app.include_router(frontend_router)