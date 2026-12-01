"""Add isolated simulation runs and synthetic appointment assignments.

Revision ID: f1a93d5c7e20
Revises: b9ebfe71bb17
Create Date: 2026-12-01 00:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f1a93d5c7e20"
down_revision: str | Sequence[str] | None = "b9ebfe71bb17"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "simulation_runs",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("appointment_date", sa.Date(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("parameters", sa.JSON(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_simulation_runs_appointment_date"),
        "simulation_runs",
        ["appointment_date"],
        unique=False,
    )
    op.create_table(
        "simulation_appointment_assignments",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("run_id", sa.Integer(), nullable=False),
        sa.Column("dataset_appointment_number", sa.Integer(), nullable=False),
        sa.Column("policy_key", sa.String(length=16), nullable=False),
        sa.Column("session_index", sa.Integer(), nullable=False),
        sa.Column("slot_index", sa.Integer(), nullable=True),
        sa.Column("position_in_slot", sa.Integer(), nullable=True),
        sa.Column("scheduled_at", sa.DateTime(timezone=False), nullable=True),
        sa.CheckConstraint(
            "policy_key IN ('baseline', 'rule')", name="ck_simulation_assignment_policy"
        ),
        sa.CheckConstraint(
            "session_index >= 0", name="ck_simulation_assignment_session_non_negative"
        ),
        sa.CheckConstraint(
            "slot_index IS NULL OR slot_index >= 0",
            name="ck_simulation_assignment_slot_non_negative",
        ),
        sa.CheckConstraint(
            "position_in_slot IS NULL OR position_in_slot >= 0",
            name="ck_simulation_assignment_position_non_negative",
        ),
        sa.CheckConstraint(
            "(slot_index IS NULL AND position_in_slot IS NULL AND scheduled_at IS NULL) OR "
            "(slot_index IS NOT NULL AND position_in_slot IS NOT NULL "
            "AND scheduled_at IS NOT NULL)",
            name="ck_simulation_assignment_slot_time_consistent",
        ),
        sa.ForeignKeyConstraint(["run_id"], ["simulation_runs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["dataset_appointment_number"],
            ["dataset_appointments.appointment_number"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "run_id",
            "policy_key",
            "dataset_appointment_number",
            name="uq_simulation_assignment_run_policy_appointment",
        ),
    )
    op.create_index(
        op.f("ix_simulation_appointment_assignments_run_id"),
        "simulation_appointment_assignments",
        ["run_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_simulation_appointment_assignments_dataset_appointment_number"),
        "simulation_appointment_assignments",
        ["dataset_appointment_number"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        op.f("ix_simulation_appointment_assignments_dataset_appointment_number"),
        table_name="simulation_appointment_assignments",
    )
    op.drop_index(
        op.f("ix_simulation_appointment_assignments_run_id"),
        table_name="simulation_appointment_assignments",
    )
    op.drop_table("simulation_appointment_assignments")
    op.drop_index(op.f("ix_simulation_runs_appointment_date"), table_name="simulation_runs")
    op.drop_table("simulation_runs")
