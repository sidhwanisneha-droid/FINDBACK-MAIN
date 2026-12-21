from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from app.database.session import get_db
from app.models.user import User
from app.models.item import Item
from app.models.match import Match
from app.schemas.user import UserResponse, UserProfileUpdate
from app.utils.security import get_current_user

router = APIRouter(prefix="/api/users", tags=["Users"])

@router.get("/me", response_model=UserResponse)
def get_profile(current_user: User = Depends(get_current_user)):
    return current_user

@router.put("/me", response_model=UserResponse)
def update_profile(
    payload: UserProfileUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    if payload.full_name is not None:
        current_user.full_name = payload.full_name.strip()
    if payload.hostel_block is not None:
        current_user.hostel_block = payload.hostel_block.strip()
    if payload.room_number is not None:
        current_user.room_number = payload.room_number.strip()

    db.commit()
    db.refresh(current_user)
    return current_user

@router.get("/stats")
def get_stats(db: Session = Depends(get_db)):
    """Live statistics from real SQL records for dashboard."""
    lost_count = db.query(Item).filter(Item.type == "LOST", Item.status != "RESOLVED").count()
    found_count = db.query(Item).filter(Item.type == "FOUND", Item.status != "RESOLVED").count()
    matches_count = db.query(Match).filter(Match.status != "REJECTED").count()
    resolved_count = db.query(Item).filter(Item.status == "RESOLVED").count()

    return {
        "lost_items": lost_count,
        "found_items": found_count,
        "possible_matches": matches_count,
        "resolved_items": resolved_count
    }
