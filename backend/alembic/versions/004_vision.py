"""Vision agents, cameras and events

Revision ID: 004
Revises: 003
Create Date: 2026-11-30
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "004"
down_revision: Union[str, None] = "003"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "vision_agents",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE",
                                                          name="fk_vision_agents_user_id_users"), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("facility_name", sa.String(200), nullable=True),
        sa.Column("key_hash", sa.String(64), nullable=False),
        sa.Column("key_prefix", sa.String(12), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("agent_version", sa.String(40), nullable=True),
        sa.Column("revoked", sa.Boolean(), nullable=False),
    )
    op.create_index("ix_vision_agents_id", "vision_agents", ["id"])
    op.create_index("ix_vision_agents_user_id", "vision_agents", ["user_id"])
    op.create_index("ix_vision_agents_key_hash", "vision_agents", ["key_hash"], unique=True)

    op.create_table(
        "vision_cameras",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("agent_id", sa.Integer(), sa.ForeignKey("vision_agents.id", ondelete="CASCADE",
                                                           name="fk_vision_cameras_agent_id_vision_agents"),
                  nullable=False),
        sa.Column("camera_key", sa.String(40), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("zones_json", sa.JSON(), nullable=True),
        sa.Column("status", sa.String(20), nullable=True),
        sa.Column("health_json", sa.JSON(), nullable=True),
        sa.Column("counts_json", sa.JSON(), nullable=True),
        sa.Column("occupancy_json", sa.JSON(), nullable=True),
        sa.Column("last_snapshot_event_id", sa.Integer(), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("agent_id", "camera_key", name="uq_vision_cameras_agent_camera"),
    )
    op.create_index("ix_vision_cameras_id", "vision_cameras", ["id"])
    op.create_index("ix_vision_cameras_agent_id", "vision_cameras", ["agent_id"])

    op.create_table(
        "vision_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("agent_id", sa.Integer(), sa.ForeignKey("vision_agents.id", ondelete="CASCADE",
                                                           name="fk_vision_events_agent_id_vision_agents"),
                  nullable=False),
        sa.Column("camera_id", sa.Integer(), sa.ForeignKey("vision_cameras.id", ondelete="CASCADE",
                                                            name="fk_vision_events_camera_id_vision_cameras"),
                  nullable=False),
        sa.Column("event_uid", sa.String(32), nullable=False),
        sa.Column("type", sa.String(30), nullable=False),
        sa.Column("severity", sa.String(10), nullable=False),
        sa.Column("zone_name", sa.String(80), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("details_json", sa.JSON(), nullable=True),
        sa.Column("snapshot", sa.LargeBinary(), nullable=True),
        sa.Column("acknowledged_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("agent_id", "event_uid", name="uq_vision_events_agent_uid"),
    )
    op.create_index("ix_vision_events_id", "vision_events", ["id"])
    op.create_index("ix_vision_events_agent_id", "vision_events", ["agent_id"])
    op.create_index("ix_vision_events_started_at", "vision_events", ["started_at"])


def downgrade() -> None:
    op.drop_table("vision_events")
    op.drop_table("vision_cameras")
    op.drop_table("vision_agents")
