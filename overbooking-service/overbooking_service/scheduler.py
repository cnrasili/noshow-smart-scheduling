from datetime import UTC, datetime, timedelta

from apscheduler.schedulers.background import BackgroundScheduler

from noshow_db import SessionLocal
from overbooking_service.config import settings
from overbooking_service.demo import DemoDays
from overbooking_service.dispatcher import dispatch_due
from overbooking_service.predictor import Predictor
from overbooking_service.recovery import recover_lost_bookings
from overbooking_service.sender import DemoSmsSender


def run_dispatch() -> None:
    with SessionLocal() as session:
        dispatch_due(session, DemoSmsSender(), datetime.now(UTC), settings.reminders.max_attempts)


def run_recovery() -> None:
    with SessionLocal() as session:
        recover_lost_bookings(
            session,
            datetime.now(UTC),
            timedelta(hours=settings.message_recovery.lookback_hours),
            settings.clinic_timezone,
            settings.reminders,
            settings.ab_test,
        )


def run_demo(demo: DemoDays) -> None:
    with SessionLocal() as session:
        demo.fill(session, datetime.now(UTC))


def start_scheduler(predictor: Predictor) -> BackgroundScheduler:
    """Start the message dispatcher, the recovery of lost bookings and the demo days."""
    scheduler = BackgroundScheduler(timezone=UTC)
    scheduler.add_job(
        run_dispatch,
        "interval",
        seconds=settings.reminders.dispatch_interval_seconds,
        max_instances=1,
        coalesce=True,
    )
    if settings.message_recovery.enabled:
        # The first run at startup covers bookings made while the service was down
        scheduler.add_job(
            run_recovery,
            "interval",
            seconds=settings.message_recovery.interval_seconds,
            next_run_time=datetime.now(UTC),
            max_instances=1,
            coalesce=True,
        )
    if settings.demo.enabled:
        # The first run at startup covers the days on which the service was down
        scheduler.add_job(
            run_demo,
            "interval",
            args=[DemoDays(predictor, settings)],
            seconds=settings.demo.interval_seconds,
            next_run_time=datetime.now(UTC),
            max_instances=1,
            coalesce=True,
        )
    scheduler.start()
    return scheduler
