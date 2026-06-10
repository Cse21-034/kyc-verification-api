#!/usr/bin/env python3
"""
Image retention purge job.

Deletes raw KYC image files whose files_expire_at is in the past,
then nulls document_path / selfie_path on the VerificationSession row.
The Verification audit record (OCR result, decision, etc.) is NOT touched —
only the raw files are removed.

Usage
-----
Direct script:
    python src/jobs/purge_images.py
    python src/jobs/purge_images.py --dry-run

As a module:
    python -m src.jobs.purge_images

Cron example (run at 02:00 every day):
    0 2 * * * cd /app && python -m src.jobs.purge_images >> /var/log/kyc_purge.log 2>&1
"""

import logging
import sys
from datetime import datetime
from pathlib import Path

# Allow running as a top-level script without installing the package
_project_root = Path(__file__).resolve().parents[2]
if str(_project_root) not in sys.path:
    sys.path.insert(0, str(_project_root))

from dotenv import load_dotenv
load_dotenv()

from sqlalchemy import or_
from src.database.core import SessionLocal
from src.entities.verification_session import VerificationSession
from src.infrastructure.file_storage import get_storage_service

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)-8s %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger(__name__)


def purge_expired_images(dry_run: bool = False) -> int:
    """
    Delete image files past their retention date and null the stored paths.

    Args:
        dry_run: Log what would be deleted without actually deleting.

    Returns:
        Number of sessions whose files were purged (0 in dry-run mode).
    """
    storage = get_storage_service()
    db = SessionLocal()
    purged = 0

    try:
        now = datetime.utcnow()

        # Sessions with at least one stored file path that has passed its expiry
        sessions = (
            db.query(VerificationSession)
            .filter(
                VerificationSession.files_expire_at <= now,
                or_(
                    VerificationSession.document_path.isnot(None),
                    VerificationSession.selfie_path.isnot(None),
                ),
            )
            .all()
        )

        logger.info(f"Found {len(sessions)} session(s) with expired image files.")

        for session in sessions:
            if session.document_path:
                if dry_run:
                    logger.info(f"[DRY RUN] Would delete document: {session.document_path}")
                else:
                    storage.delete_image(session.document_path)
                    session.document_path = None

            if session.selfie_path:
                if dry_run:
                    logger.info(f"[DRY RUN] Would delete selfie:   {session.selfie_path}")
                else:
                    storage.delete_image(session.selfie_path)
                    session.selfie_path = None

            if not dry_run:
                purged += 1
                logger.info(f"Purged images for session {session.id}")

        if not dry_run:
            db.commit()
            logger.info(f"Committed.  {purged} session(s) purged.")

    except Exception as exc:
        logger.error(f"Purge job failed: {exc}")
        if not dry_run:
            db.rollback()
        raise
    finally:
        db.close()

    return purged


if __name__ == "__main__":
    dry = "--dry-run" in sys.argv
    count = purge_expired_images(dry_run=dry)
    prefix = "[DRY RUN] " if dry else ""
    logger.info(f"{prefix}Done. {count} session(s) cleaned.")
