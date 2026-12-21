from datetime import datetime
from typing import Optional
from pydantic import BaseModel
from app.schemas.item import ItemPublicResponse

class MatchResponse(BaseModel):
    id: int
    lost_item_id: int
    found_item_id: int
    image_similarity: float      # e.g. 0.892
    text_similarity: float       # e.g. 0.765
    text_scorer_version: Optional[str] = None
    location_relevance: float = 0.0
    date_relevance: float = 0.0
    category_compatibility: float = 0.0
    context_score: float = 0.0
    threshold: float = 0.70
    decision: str = "MATCH"
    similarity_score: float      # e.g. 0.854 -> 85.4%
    status: str                  # PENDING, ACCEPTED, REJECTED
    created_at: datetime

    lost_item: Optional[ItemPublicResponse] = None
    found_item: Optional[ItemPublicResponse] = None

    # Flags for current user context
    is_lost_owner: Optional[bool] = False
    is_found_reporter: Optional[bool] = False

    class Config:
        from_attributes = True

class MatchStatusUpdate(BaseModel):
    status: str  # ACCEPTED or REJECTED
