from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from sqlalchemy import or_, desc
from typing import List

from app.database.session import get_db
from app.models.match import Match
from app.models.item import Item
from app.models.user import User
from app.schemas.match import MatchResponse, MatchStatusUpdate
from app.utils.security import get_current_user
from app.routes.items import item_to_public_dict

router = APIRouter(prefix="/api/matches", tags=["Matches"])

def match_to_response(match: Match, current_user_id: int) -> dict:
    return {
        "id": match.id,
        "lost_item_id": match.lost_item_id,
        "found_item_id": match.found_item_id,
        "image_similarity": match.image_similarity,
        "text_similarity": match.text_similarity,
        "text_scorer_version": match.text_scorer_version,
        "location_relevance": match.location_relevance,
        "date_relevance": match.date_relevance,
        "category_compatibility": match.category_compatibility,
        "context_score": match.context_score,
        "threshold": match.threshold,
        "decision": match.decision,
        "similarity_score": match.similarity_score,
        "status": match.status,
        "created_at": match.created_at,
        "lost_item": item_to_public_dict(match.lost_item) if match.lost_item else None,
        "found_item": item_to_public_dict(match.found_item) if match.found_item else None,
        "is_lost_owner": match.lost_item.user_id == current_user_id if match.lost_item else False,
        "is_found_reporter": match.found_item.user_id == current_user_id if match.found_item else False
    }

@router.get("", response_model=List[MatchResponse])
def get_user_matches(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    # Retrieve matches where the current user is either the owner of the lost item or reporter of found item
    matches = db.query(Match).join(Item, or_(Match.lost_item_id == Item.id, Match.found_item_id == Item.id))        .filter(Item.user_id == current_user.id)        .order_by(desc(Match.similarity_score))        .all()

    # Deduplicate matches
    seen = set()
    result = []
    for m in matches:
        if m.id not in seen:
            seen.add(m.id)
            result.append(match_to_response(m, current_user.id))
    return result

@router.get("/{id}", response_model=MatchResponse)
def get_match_details(
    id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    match = db.query(Match).filter(Match.id == id).first()
    if not match:
        raise HTTPException(status_code=404, detail="Match record not found.")

    # Authorization: user must be lost owner or found reporter
    if match.lost_item.user_id != current_user.id and match.found_item.user_id != current_user.id:
        raise HTTPException(status_code=403, detail="Not authorized to view this match.")

    return match_to_response(match, current_user.id)

@router.put("/{id}")
def update_match_status(
    id: int,
    payload: MatchStatusUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    match = db.query(Match).filter(Match.id == id).first()
    if not match:
        raise HTTPException(status_code=404, detail="Match record not found.")

    if match.lost_item.user_id != current_user.id and match.found_item.user_id != current_user.id:
        raise HTTPException(status_code=403, detail="Not authorized to modify this match.")

    if payload.status not in ("ACCEPTED", "REJECTED"):
        raise HTTPException(status_code=400, detail="Invalid status. Choose ACCEPTED or REJECTED.")

    match.status = payload.status
    if payload.status == "REJECTED":
        # Check if items have other active matches
        for it in [match.lost_item, match.found_item]:
            active = db.query(Match).filter(
                or_(Match.lost_item_id == it.id, Match.found_item_id == it.id),
                Match.id != match.id,
                Match.status != "REJECTED"
            ).count()
            if active == 0 and it.status == "POSSIBLE_MATCH":
                it.status = "SEARCHING"

    db.commit()
    return {"message": f"Match status updated to {payload.status}."}
