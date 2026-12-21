from datetime import datetime
from typing import Optional, List
from pydantic import BaseModel, Field

class ItemCreate(BaseModel):
    type: str = Field(..., pattern="^(LOST|FOUND)$")
    title: str = Field(..., min_length=3, max_length=255)
    description: str = Field(..., min_length=5)
    category: Optional[str] = Field(None, max_length=80)
    campus_location: str = Field(..., min_length=2, max_length=100)
    location_details: Optional[str] = Field(None, max_length=255)
    date_time: Optional[datetime] = None

class ItemUpdate(BaseModel):
    title: Optional[str] = None
    description: Optional[str] = None
    category: Optional[str] = None
    campus_location: Optional[str] = None
    location_details: Optional[str] = None
    status: Optional[str] = None

class ItemPublicResponse(BaseModel):
    """Public view of an item - Room number and private contact are strictly omitted."""
    id: int
    user_id: int
    type: str
    title: str
    description: str
    category: Optional[str] = None
    image_path: str
    campus_location: str
    location_details: Optional[str] = None
    location: Optional[str] = None
    hostel_block: Optional[str] = None
    date_time: datetime
    status: str
    created_at: datetime
    owner_name: Optional[str] = None

    class Config:
        from_attributes = True

class PaginatedItemsResponse(BaseModel):
    items: List[ItemPublicResponse]
    total: int
    page: int
    limit: int
    pages: int
