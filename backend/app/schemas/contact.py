from datetime import datetime
from typing import Optional
from pydantic import BaseModel, Field

class ContactRequestCreate(BaseModel):
    match_id: int
    message: str = Field(..., min_length=2, max_length=2000)

class ContactRequestResponse(BaseModel):
    id: int
    match_id: int
    sender_id: int
    receiver_id: int
    sender_name: Optional[str] = None
    receiver_name: Optional[str] = None
    message: str
    status: str
    created_at: datetime

    class Config:
        from_attributes = True
