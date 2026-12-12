"""Keeps the department's slots open for the coming weeks while the web backend runs."""

import logging
from threading import Event

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from noshow_db.models.core import Doctor
from noshow_db.session import SessionLocal
from web_backend.slots import open_coming_days

logger = logging.getLogger(__name__)

# A new day is opened within an hour after midnight
CHECK_SECONDS = 3600
# Wait after a failure, for example while the database is starting
RETRY_SECONDS = 60


def open_slots() -> None:
    """Open the coming days of the department; nothing happens before it exists."""
    with SessionLocal() as db:
        for doctor_id in db.scalars(select(Doctor.id)).all():
            open_coming_days(db, doctor_id)
        db.commit()


def keep_slots_open(stop: Event) -> None:
    """Open the missing slots now and then every hour, until stopped."""
    delay = 0
    while not stop.wait(delay):
        try:
            open_slots()
            delay = CHECK_SECONDS
        except SQLAlchemyError as error:
            logger.warning("The coming days could not be opened: %r", error)
            delay = RETRY_SECONDS
