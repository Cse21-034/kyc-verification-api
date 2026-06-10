from typing import Optional
from uuid import UUID

from fastapi import APIRouter, File, Form, UploadFile, status

from ..auth.apikey import ApiKeyAuth
from ..database.core import DbSession
from . import models, service

router = APIRouter(
    prefix="/v1",
    tags=["Verification"],
)


# ------------------------------------------------------------------ #
# 1. Create a verification session                                     #
# ------------------------------------------------------------------ #

@router.post(
    "/verification-sessions",
    response_model=models.SessionCreateResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_verification_session(db: DbSession, ctx: ApiKeyAuth):
    """
    Create a new verification session.
    Returns a one-time session_token — supply it in subsequent upload and submit calls.
    """
    session, raw_token = service.create_session(db, ctx.account)
    return models.SessionCreateResponse(
        session_id=session.id,
        session_token=raw_token,
        expires_at=session.expires_at,
    )


# ------------------------------------------------------------------ #
# 2. Upload ID document                                                #
# ------------------------------------------------------------------ #

@router.post(
    "/sessions/{token}/documents",
    response_model=models.UploadResponse,
)
async def upload_document(
    token: str,
    db: DbSession,
    ctx: ApiKeyAuth,
    image: UploadFile = File(..., description="ID / passport / driver's licence image"),
    doc_type: Optional[str] = Form(
        None,
        description="Document type hint: national_id | passport | drivers_licence",
    ),
):
    """
    Upload the identity document for a session.
    In test mode (test key) files are NOT stored; the filename drives mock outcome.
    """
    file_bytes = await image.read()
    session = service.upload_document(
        db=db,
        account=ctx.account,
        raw_token=token,
        file_bytes=file_bytes,
        filename=image.filename or "",
        content_type=image.content_type,
        doc_type=doc_type,
        is_test_mode=ctx.is_test_mode,
    )
    return models.UploadResponse(session_id=session.id, message="Document uploaded successfully")


# ------------------------------------------------------------------ #
# 3. Upload selfie                                                     #
# ------------------------------------------------------------------ #

@router.post(
    "/sessions/{token}/selfie",
    response_model=models.UploadResponse,
)
async def upload_selfie(
    token: str,
    db: DbSession,
    ctx: ApiKeyAuth,
    image: UploadFile = File(..., description="Selfie / portrait photograph"),
):
    """
    Upload the selfie for a session.
    In test mode files are NOT stored.
    """
    file_bytes = await image.read()
    session = service.upload_selfie(
        db=db,
        account=ctx.account,
        raw_token=token,
        file_bytes=file_bytes,
        filename=image.filename or "",
        content_type=image.content_type,
        is_test_mode=ctx.is_test_mode,
    )
    return models.UploadResponse(session_id=session.id, message="Selfie uploaded successfully")


# ------------------------------------------------------------------ #
# 4. Submit — runs OCR → face-match → decision inline                 #
# ------------------------------------------------------------------ #

@router.post(
    "/sessions/{token}/submit",
    response_model=models.VerificationResponse,
)
async def submit_session(token: str, db: DbSession, ctx: ApiKeyAuth):
    """
    Trigger verification.  Requires document and selfie already uploaded.
    Runs OCR + face-match + decision engine synchronously and returns the result.
    The same result is re-fetchable via GET /v1/verifications/{id}.
    """
    verification = service.submit(
        db=db,
        account=ctx.account,
        raw_token=token,
        is_test_mode=ctx.is_test_mode,
    )
    return models.VerificationResponse.model_validate(verification)


# ------------------------------------------------------------------ #
# 5. Get result (polling path)                                         #
# ------------------------------------------------------------------ #

@router.get(
    "/verifications/{verification_id}",
    response_model=models.VerificationResponse,
)
async def get_verification(verification_id: UUID, db: DbSession, ctx: ApiKeyAuth):
    """
    Retrieve a verification result by ID.
    Returns 404 if the record does not belong to the authenticated account.
    """
    verification = service.get_verification(db, ctx.account.id, verification_id)
    return models.VerificationResponse.model_validate(verification)
