from datetime import datetime
from app.utils.time import utc_now
from sqlalchemy import Column, Integer, String, DateTime, ForeignKey, Text, Float
from sqlalchemy.orm import relationship
from app.database.base import Base

class Claim(Base):
    __tablename__ = "claims"
    id = Column(Integer, primary_key=True, index=True)
    item_id = Column(Integer, ForeignKey("items.id"), nullable=False, index=True)
    match_id = Column(Integer, ForeignKey("matches.id"), nullable=True, index=True)
    claimant_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    reviewer_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    verification_question = Column(Text, nullable=False)
    verification_answer_hash = Column(String(256), nullable=False)
    verification_passed = Column(Integer, nullable=False, default=0)
    status = Column(String(20), nullable=False, default="PENDING", index=True)
    created_at = Column(DateTime, nullable=False, default=utc_now)
    reviewed_at = Column(DateTime, nullable=True)
    reviewed_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    reviewer_note = Column(Text, nullable=True)
    item = relationship("Item")
    claimant = relationship("User", foreign_keys=[claimant_id])
    reviewer = relationship("User", foreign_keys=[reviewer_id])
    recovery = relationship("RecoveryCase", back_populates="claim", uselist=False, cascade="all, delete-orphan")

class RecoveryCase(Base):
    __tablename__ = "recovery_cases"
    id = Column(Integer, primary_key=True, index=True)
    claim_id = Column(Integer, ForeignKey("claims.id"), nullable=False, unique=True, index=True)
    status = Column(String(20), nullable=False, default="APPROVED", index=True)
    scheduled_at = Column(DateTime, nullable=True)
    confirmed_at = Column(DateTime, nullable=True)
    returned_at = Column(DateTime, nullable=True)
    closed_at = Column(DateTime, nullable=True)
    last_actor_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime, nullable=False, default=utc_now)
    claim = relationship("Claim", back_populates="recovery")
    last_actor = relationship("User")
    actions = relationship("RecoveryAction", back_populates="recovery", order_by="RecoveryAction.created_at", cascade="all, delete-orphan")

class RecoveryAction(Base):
    __tablename__ = "recovery_actions"
    id = Column(Integer, primary_key=True, index=True)
    recovery_id = Column(Integer, ForeignKey("recovery_cases.id"), nullable=False, index=True)
    actor_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    action = Column(String(40), nullable=False)
    from_status = Column(String(20), nullable=True)
    to_status = Column(String(20), nullable=False)
    note = Column(Text, nullable=True)
    created_at = Column(DateTime, nullable=False, default=utc_now)
    recovery = relationship("RecoveryCase", back_populates="actions")
    actor = relationship("User")

class EvaluationPair(Base):
    __tablename__ = "evaluation_pairs"
    id = Column(Integer, primary_key=True, index=True)
    lost_item_id = Column(Integer, ForeignKey("items.id"), nullable=False, index=True)
    found_item_id = Column(Integer, ForeignKey("items.id"), nullable=False, index=True)
    label = Column(Integer, nullable=False)
    split = Column(String(12), nullable=False, default="validation")
    image_score = Column(Float, nullable=False, default=0.0)
    text_score = Column(Float, nullable=False, default=0.0)
    text_scorer_version = Column(String(80), nullable=True)  # Null for legacy evaluation snapshots
    combined_score = Column(Float, nullable=False, default=0.0)
    threshold = Column(Float, nullable=False, default=0.70)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime, nullable=False, default=utc_now)
    lost_item = relationship("Item", foreign_keys=[lost_item_id])
    found_item = relationship("Item", foreign_keys=[found_item_id])
