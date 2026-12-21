from datetime import datetime
from app.utils.time import utc_now
from sqlalchemy import Column, Integer, Float, String, DateTime, ForeignKey
from sqlalchemy.orm import relationship
from app.database.base import Base

class Match(Base):
    __tablename__ = "matches"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    lost_item_id = Column(Integer, ForeignKey("items.id"), nullable=False, index=True)
    found_item_id = Column(Integer, ForeignKey("items.id"), nullable=False, index=True)
    image_similarity = Column(Float, nullable=False)  # 0.0 to 1.0
    text_similarity = Column(Float, nullable=False)   # 0.0 to 1.0
    text_scorer_version = Column(String(80), nullable=True)  # Null for legacy match scores
    location_relevance = Column(Float, nullable=False, default=0.0)
    date_relevance = Column(Float, nullable=False, default=0.0)
    category_compatibility = Column(Float, nullable=False, default=0.0)
    context_score = Column(Float, nullable=False, default=0.0)
    threshold = Column(Float, nullable=False, default=0.70)
    decision = Column(String(20), nullable=False, default="MATCH")
    similarity_score = Column(Float, nullable=False)  # Combined score 0.0 to 1.0 (e.g. 0.914)
    status = Column(String(50), default="PENDING", index=True, nullable=False)  # PENDING, ACCEPTED, REJECTED
    created_at = Column(DateTime, default=utc_now, nullable=False)

    lost_item = relationship("Item", foreign_keys=[lost_item_id], back_populates="lost_matches")
    found_item = relationship("Item", foreign_keys=[found_item_id], back_populates="found_matches")
    contacts = relationship("ContactRequest", back_populates="match", cascade="all, delete-orphan")
