"""
Database models using SQLAlchemy ORM
"""
from sqlalchemy import (Boolean, Column, DateTime, Float, ForeignKey, Integer, JSON, LargeBinary,
                        String, Text, UniqueConstraint)
from datetime import datetime, timezone
from sqlalchemy.orm import deferred
from app.db import Base


class User(Base):
    """Application user"""
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    email = Column(String, unique=True, index=True, nullable=False)
    hashed_password = Column(String, nullable=False)
    full_name = Column(String, nullable=True)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))


class Assessment(Base):
    """Risk Assessment record"""
    __tablename__ = "assessments"
    
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), index=True, nullable=True)  # owner
    facility_name = Column(String, nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    updated_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))
    
    # Input data
    input_data = Column(JSON, nullable=False)  # The raw form data
    
    # Results
    category_scores = Column(JSON, nullable=True)  # Dict of category -> score
    contributions = Column(JSON, nullable=True)    # Weighted contributions
    overall_score = Column(Float, nullable=True)   # Final risk score
    risk_level = Column(String, nullable=True)     # LOW, MODERATE, HIGH, CRITICAL
    
    # Additional
    notes = Column(Text, nullable=True)


class AIPrediction(Base):
    """AI model prediction record"""
    __tablename__ = "ai_predictions"
    
    id = Column(Integer, primary_key=True, index=True)
    assessment_id = Column(
        Integer,
        ForeignKey("assessments.id", ondelete="CASCADE", name="fk_ai_predictions_assessment_id_assessments"),
        index=True,
        nullable=True,
    )
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    
    # Input features
    input_features = Column(JSON, nullable=False)
    
    # Predictions
    unauthorized_access_prob = Column(Float, nullable=True)
    insider_threat_prob = Column(Float, nullable=True)
    emergency_failure_prob = Column(Float, nullable=True)
    perimeter_breach_prob = Column(Float, nullable=True)
    
    # Explanations
    shap_values = Column(JSON, nullable=True)


def _now():
    return datetime.now(timezone.utc)


class VisionAgent(Base):
    """An on-site camera agent. Authenticates with a key whose SHA-256 is stored."""
    __tablename__ = "vision_agents"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE", name="fk_vision_agents_user_id_users"),
                     index=True, nullable=False)
    name = Column(String(100), nullable=False)
    facility_name = Column(String(200), nullable=True)
    key_hash = Column(String(64), nullable=False, unique=True, index=True)
    key_prefix = Column(String(12), nullable=False)
    created_at = Column(DateTime(timezone=True), default=_now)
    last_seen_at = Column(DateTime(timezone=True), nullable=True)
    agent_version = Column(String(40), nullable=True)
    revoked = Column(Boolean, default=False, nullable=False)


class VisionCamera(Base):
    """A camera as last reported by its agent's heartbeat."""
    __tablename__ = "vision_cameras"
    __table_args__ = (UniqueConstraint("agent_id", "camera_key", name="uq_vision_cameras_agent_camera"),)

    id = Column(Integer, primary_key=True, index=True)
    agent_id = Column(Integer, ForeignKey("vision_agents.id", ondelete="CASCADE",
                                          name="fk_vision_cameras_agent_id_vision_agents"),
                      index=True, nullable=False)
    camera_key = Column(String(40), nullable=False)
    name = Column(String(100), nullable=False)
    zones_json = Column(JSON, nullable=True)
    status = Column(String(20), nullable=True)
    health_json = Column(JSON, nullable=True)      # includes {"daily": {date: {observed, healthy}}}
    counts_json = Column(JSON, nullable=True)
    occupancy_json = Column(JSON, nullable=True)
    last_snapshot_event_id = Column(Integer, nullable=True)   # no FK: avoids a cycle with events
    updated_at = Column(DateTime(timezone=True), default=_now, onupdate=_now)


class VisionEvent(Base):
    """Something a camera agent saw (intrusion, blocked exit, camera fault...)."""
    __tablename__ = "vision_events"
    __table_args__ = (UniqueConstraint("agent_id", "event_uid", name="uq_vision_events_agent_uid"),)

    id = Column(Integer, primary_key=True, index=True)
    agent_id = Column(Integer, ForeignKey("vision_agents.id", ondelete="CASCADE",
                                          name="fk_vision_events_agent_id_vision_agents"),
                      index=True, nullable=False)
    camera_id = Column(Integer, ForeignKey("vision_cameras.id", ondelete="CASCADE",
                                           name="fk_vision_events_camera_id_vision_cameras"),
                       nullable=False)
    event_uid = Column(String(32), nullable=False)
    type = Column(String(30), nullable=False)
    severity = Column(String(10), nullable=False)
    zone_name = Column(String(80), nullable=True)
    started_at = Column(DateTime(timezone=True), nullable=False, index=True)
    details_json = Column(JSON, nullable=True)
    # Deferred: feeds and evidence never need the photo bytes; only the snapshot route loads them.
    snapshot = deferred(Column(LargeBinary, nullable=True))
    acknowledged_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=_now)
