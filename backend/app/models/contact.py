from datetime import datetime
from app.utils.time import utc_now
from sqlalchemy import Column, Integer, Text, String, DateTime, ForeignKey
from sqlalchemy.orm import relationship
from app.database.base import Base

class ContactRequest(Base):
    __tablename__ = "contact_requests"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    match_id = Column(Integer, ForeignKey("matches.id"), nullable=False, index=True)
    sender_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    receiver_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    message = Column(Text, nullable=False)
    status = Column(String(50), default="OPEN", nullable=False)  # OPEN, RESOLVED
    created_at = Column(DateTime, default=utc_now, nullable=False)

    match = relationship("Match", back_populates="contacts")
    sender = relationship("User", foreign_keys=[sender_id], back_populates="sent_contacts")
    receiver = relationship("User", foreign_keys=[receiver_id], back_populates="received_contacts")
