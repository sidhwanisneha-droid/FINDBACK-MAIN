from datetime import datetime
from app.utils.time import utc_now
from sqlalchemy import Column, Integer, String, Text, DateTime, ForeignKey
from sqlalchemy.orm import relationship
from app.database.base import Base

CAMPUS_LOCATIONS = [
    "Library",
    "Canteen",
    "Classroom",
    "Parking",
    "Reception",
    "Sports Ground",
    "Campus Gate",
    "Other"
]

class Item(Base):
    __tablename__ = "items"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    type = Column(String(10), nullable=False, index=True)  # 'LOST' or 'FOUND'
    title = Column(String(255), nullable=False)
    description = Column(Text, nullable=False)
    category = Column(String(80), nullable=True, index=True)
    image_path = Column(String(500), nullable=False)
    campus_location = Column(String(100), nullable=False, index=True)  # Library, Canteen, etc.
    location_details = Column(String(255), nullable=True)  # e.g. '2nd floor study table 4'
    verification_question = Column(String(500), nullable=True)
    verification_answer_hash = Column(String(256), nullable=True)
    date_time = Column(DateTime, nullable=False, default=utc_now)
    handover_status = Column(String(50), nullable=True)  # 'I have the item' or 'Handed to Reception'
    status = Column(String(50), default="SEARCHING", index=True, nullable=False)  # SEARCHING, POSSIBLE_MATCH, MATCHED, RESOLVED
    embedding = Column(Text, nullable=True)  # JSON string of 576 floats
    # Null for legacy/unverified vectors. Never infer provenance from vector dimension.
    embedding_model = Column(String(160), nullable=True)
    created_at = Column(DateTime, default=utc_now, nullable=False)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now, nullable=False)

    owner = relationship("User", back_populates="items")
    lost_matches = relationship("Match", foreign_keys="Match.lost_item_id", back_populates="lost_item", cascade="all, delete-orphan")
    found_matches = relationship("Match", foreign_keys="Match.found_item_id", back_populates="found_item", cascade="all, delete-orphan")
