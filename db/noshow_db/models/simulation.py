"""Synthetic appointment plans created by simulation runs."""

from datetime import date, datetime

from sqlalchemy import (
    JSON,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from noshow_db.base import Base


class SimulationRun(Base):
    __tablename__ = "simulation_runs"

    id: Mapped[int] = mapped_column(primary_key=True)
    appointment_date: Mapped[date] = mapped_column(Date, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    parameters: Mapped[dict] = mapped_column(JSON)


class SimulationAppointmentAssignment(Base):
    __tablename__ = "simulation_appointment_assignments"
    __table_args__ = (
        UniqueConstraint(
            "run_id",
            "policy_key",
            "dataset_appointment_number",
            name="uq_simulation_assignment_run_policy_appointment",
        ),
        CheckConstraint(
            "policy_key IN ('baseline', 'rule')", name="ck_simulation_assignment_policy"
        ),
        CheckConstraint("session_index >= 0", name="ck_simulation_assignment_session_non_negative"),
        CheckConstraint(
            "slot_index IS NULL OR slot_index >= 0",
            name="ck_simulation_assignment_slot_non_negative",
        ),
        CheckConstraint(
            "position_in_slot IS NULL OR position_in_slot >= 0",
            name="ck_simulation_assignment_position_non_negative",
        ),
        CheckConstraint(
            "(slot_index IS NULL AND position_in_slot IS NULL AND scheduled_at IS NULL) OR "
            "(slot_index IS NOT NULL AND position_in_slot IS NOT NULL "
            "AND scheduled_at IS NOT NULL)",
            name="ck_simulation_assignment_slot_time_consistent",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(
        ForeignKey("simulation_runs.id", ondelete="CASCADE"), index=True
    )
    dataset_appointment_number: Mapped[int] = mapped_column(
        ForeignKey("dataset_appointments.appointment_number", ondelete="CASCADE"), index=True
    )
    policy_key: Mapped[str] = mapped_column(String(16))
    session_index: Mapped[int] = mapped_column(Integer)
    slot_index: Mapped[int | None] = mapped_column(Integer)
    position_in_slot: Mapped[int | None] = mapped_column(Integer)
    # Synthetic local clinic time, anchored to the run's appointment date.
    scheduled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=False))
