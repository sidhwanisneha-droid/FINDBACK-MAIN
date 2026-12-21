from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from sqlalchemy import desc
from typing import List

from app.database.session import get_db
from app.models.contact import ContactRequest
from app.models.match import Match
from app.models.user import User
from app.models.notification import Notification
from app.schemas.contact import ContactRequestCreate, ContactRequestResponse
from app.utils.security import get_current_user

router = APIRouter(prefix="/api/contact", tags=["Contact"])

@router.post("", response_model=ContactRequestResponse, status_code=status.HTTP_201_CREATED)
def create_contact_message(
    payload: ContactRequestCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    match = db.query(Match).filter(Match.id == payload.match_id).first()
    if not match:
        raise HTTPException(status_code=404, detail="Match not found.")

    # Determine receiver: if sender is lost owner, receiver is found reporter, and vice-versa
    if current_user.id == match.lost_item.user_id:
        receiver_id = match.found_item.user_id
    elif current_user.id == match.found_item.user_id:
        receiver_id = match.lost_item.user_id
    else:
        raise HTTPException(status_code=403, detail="You are not authorized to message on this match.")

    req = ContactRequest(
        match_id=match.id,
        sender_id=current_user.id,
        receiver_id=receiver_id,
        message=payload.message.strip(),
        status="OPEN"
    )
    db.add(req)

    # Dispatch notification to recipient
    notif = Notification(
        user_id=receiver_id,
        title="New Message Regarding Match",
        message=f"{current_user.full_name} sent a message regarding '{match.lost_item.title}'.",
        link=f"/matches/{match.id}"
    )
    db.add(notif)
    db.commit()
    db.refresh(req)

    return {
        "id": req.id,
        "match_id": req.match_id,
        "sender_id": req.sender_id,
        "receiver_id": req.receiver_id,
        "sender_name": current_user.full_name,
        "receiver_name": req.receiver.full_name,
        "message": req.message,
        "status": req.status,
        "created_at": req.created_at
    }

@router.get("/{match_id}", response_model=List[ContactRequestResponse])
def get_match_messages(
    match_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    match = db.query(Match).filter(Match.id == match_id).first()
    if not match:
        raise HTTPException(status_code=404, detail="Match not found.")

    if current_user.id not in (match.lost_item.user_id, match.found_item.user_id):
        raise HTTPException(status_code=403, detail="Not authorized to view messages for this match.")

    messages = db.query(ContactRequest).filter(ContactRequest.match_id == match_id).order_by(ContactRequest.created_at.asc()).all()

    return [
        {
            "id": m.id,
            "match_id": m.match_id,
            "sender_id": m.sender_id,
            "receiver_id": m.receiver_id,
            "sender_name": m.sender.full_name,
            "receiver_name": m.receiver.full_name,
            "message": m.message,
            "status": m.status,
            "created_at": m.created_at
        }
        for m in messages
    ]
