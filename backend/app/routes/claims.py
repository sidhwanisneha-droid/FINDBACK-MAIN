import hashlib
import hmac
from datetime import datetime
from app.utils.time import utc_now
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from app.config import settings
from app.database.session import get_db
from app.models.claim import Claim, RecoveryCase, RecoveryAction
from app.models.item import Item
from app.models.match import Match
from app.models.user import User
from app.utils.security import get_current_user

router = APIRouter(prefix="/api", tags=["Claims and Recovery"])

def _answer_hash(answer: str) -> str:
    normalized = " ".join(answer.casefold().split())
    return "v2:" + hmac.new(settings.VERIFICATION_SECRET.encode(), normalized.encode(), hashlib.sha256).hexdigest()

def _answer_matches(stored: str, answer: str) -> bool:
    normalized = " ".join(answer.casefold().split())
    if stored.startswith("v2:"):
        expected = "v2:" + hmac.new(settings.VERIFICATION_SECRET.encode(), normalized.encode(), hashlib.sha256).hexdigest()
    else:  # migration-only compatibility; never derive this key from JWT_SECRET
        if not settings.LEGACY_VERIFICATION_SECRET:
            return False
        expected = hmac.new(settings.LEGACY_VERIFICATION_SECRET.encode(), normalized.encode(), hashlib.sha256).hexdigest()
    return hmac.compare_digest(stored, expected)

class VerificationSetup(BaseModel):
    question: str = Field(min_length=5, max_length=500)
    answer: str = Field(min_length=2, max_length=300)

class ClaimCreate(BaseModel):
    item_id: int
    match_id: Optional[int] = None
    answer: str = Field(min_length=1, max_length=300)

class Review(BaseModel):
    decision: str = Field(pattern="^(APPROVED|REJECTED)$")
    reviewer_note: Optional[str] = Field(None, max_length=1000)

class RecoveryUpdate(BaseModel):
    action: str = Field(pattern="^(SCHEDULE|CONFIRM_HANDOVER|CONFIRM_RETURN|CLOSE)$")
    scheduled_at: Optional[datetime] = None

def _claim_dict(c: Claim, include_result: bool = False):
    result = {"id": c.id, "item_id": c.item_id, "match_id": c.match_id,
              "claimant_id": c.claimant_id, "reviewer_id": c.reviewer_id,
              "verification_question": c.verification_question, "status": c.status,
              "created_at": c.created_at, "reviewed_at": c.reviewed_at}
    if include_result:
        result["verification_passed"] = bool(c.verification_passed)
        result["reviewer_note"] = c.reviewer_note
    if c.recovery:
        result["recovery"] = {"id": c.recovery.id, "status": c.recovery.status,
                              "scheduled_at": c.recovery.scheduled_at,
                              "confirmed_at": c.recovery.confirmed_at,
                              "returned_at": c.recovery.returned_at,
                              "closed_at": c.recovery.closed_at,
                              "last_actor_id": c.recovery.last_actor_id}
        result["recovery"]["history"] = [{"action": a.action, "from_status": a.from_status, "to_status": a.to_status, "actor_id": a.actor_id, "created_at": a.created_at, "note": a.note} for a in c.recovery.actions]
    else:
        result["recovery"] = None
    return result

@router.put("/items/{item_id}/verification")
def set_verification(item_id: int, payload: VerificationSetup,
                     current: User = Depends(get_current_user), db: Session = Depends(get_db)):
    item = db.query(Item).filter(Item.id == item_id).first()
    if not item: raise HTTPException(404, "Item not found")
    if item.type != "FOUND" or item.user_id != current.id:
        raise HTTPException(403, "Only the found-item reporter can set verification")
    item.verification_question = payload.question.strip()
    item.verification_answer_hash = _answer_hash(payload.answer)
    db.commit()
    return {"message": "Private ownership verification saved", "item_id": item.id}

@router.post("/claims", status_code=201)
def create_claim(payload: ClaimCreate, current: User = Depends(get_current_user), db: Session = Depends(get_db)):
    item = db.query(Item).filter(Item.id == payload.item_id, Item.type == "FOUND").first()
    if not item: raise HTTPException(404, "Found item not found")
    if item.user_id == current.id: raise HTTPException(403, "Reporters cannot claim their own item")
    match = None
    if payload.match_id is not None:
        match = db.query(Match).filter(Match.id == payload.match_id).first()
        if not match or match.found_item_id != item.id or match.lost_item.user_id != current.id:
            raise HTTPException(403, "Claim must reference a match involving your lost report")
        if match.status != "ACCEPTED": raise HTTPException(409, "Match must be accepted before claiming")
    if not item.verification_question or not item.verification_answer_hash:
        raise HTTPException(409, "The reporter has not configured private verification")
    duplicate = db.query(Claim).filter(Claim.item_id == item.id, Claim.claimant_id == current.id,
                                       Claim.status.in_(["PENDING", "APPROVED"])).first()
    if duplicate: raise HTTPException(409, "An active claim already exists")
    claim = Claim(item_id=item.id, match_id=match.id if match else None, claimant_id=current.id,
                  reviewer_id=item.user_id, verification_question=item.verification_question,
                  verification_answer_hash=_answer_hash(payload.answer),
                  verification_passed=int(_answer_matches(item.verification_answer_hash, payload.answer)))
    db.add(claim); db.commit(); db.refresh(claim)
    return _claim_dict(claim)

@router.get("/claims")
def list_claims(current: User = Depends(get_current_user), db: Session = Depends(get_db)):
    claims = db.query(Claim).filter((Claim.claimant_id == current.id) | (Claim.reviewer_id == current.id)).order_by(Claim.created_at.desc()).all()
    return [_claim_dict(c, include_result=(c.reviewer_id == current.id)) for c in claims]

@router.put("/claims/{claim_id}")
def review_claim(claim_id: int, payload: Review, current: User = Depends(get_current_user), db: Session = Depends(get_db)):
    claim = db.query(Claim).filter(Claim.id == claim_id).first()
    if not claim: raise HTTPException(404, "Claim not found")
    if claim.reviewer_id != current.id: raise HTTPException(403, "Only the found-item reporter may review this claim")
    if claim.status != "PENDING": raise HTTPException(409, "Claim is no longer pending")
    if payload.decision == "REJECTED" and not (payload.reviewer_note and payload.reviewer_note.strip()):
        raise HTTPException(422, "A reviewer note is required when rejecting a claim")
    if payload.decision == "APPROVED" and not claim.verification_passed:
        raise HTTPException(409, "Ownership verification did not match")
    claim.status = payload.decision; claim.reviewed_at = utc_now(); claim.reviewed_by = current.id
    claim.reviewer_note = payload.reviewer_note.strip() if payload.reviewer_note else None
    if payload.decision == "APPROVED":
        case = RecoveryCase(claim=claim, status="APPROVED", last_actor_id=current.id)
        db.add(case); db.flush()
        db.add(RecoveryAction(recovery_id=case.id, actor_id=current.id, action="CLAIM_APPROVED", from_status=None, to_status="APPROVED", note=claim.reviewer_note))
    db.commit(); db.refresh(claim)
    return _claim_dict(claim, include_result=True)

@router.put("/recovery/{case_id}")
def update_recovery(case_id: int, payload: RecoveryUpdate, current: User = Depends(get_current_user), db: Session = Depends(get_db)):
    case = db.query(RecoveryCase).filter(RecoveryCase.id == case_id).first()
    if not case: raise HTTPException(404, "Recovery case not found")
    claim = case.claim
    if current.id not in (claim.claimant_id, claim.reviewer_id): raise HTTPException(403, "Not a recovery participant")
    old_status = case.status
    if payload.action == "SCHEDULE" and case.status == "APPROVED" and current.id == claim.reviewer_id and payload.scheduled_at:
        case.status = "SCHEDULED"; case.scheduled_at = payload.scheduled_at
    elif payload.action == "CONFIRM_HANDOVER" and case.status == "SCHEDULED":
        case.status = "HANDED_OVER"; case.confirmed_at = utc_now()
    elif payload.action == "CONFIRM_RETURN" and case.status == "HANDED_OVER" and current.id == claim.claimant_id:
        case.status = "RETURNED"; case.returned_at = utc_now()
    elif payload.action == "CLOSE" and case.status == "RETURNED" and current.id in (claim.claimant_id, claim.reviewer_id):
        case.status = "CLOSED"; case.closed_at = utc_now()
        claim.item.status = "RESOLVED"
    else:
        raise HTTPException(409, "Invalid recovery action for current status or user")
    case.last_actor_id = current.id
    db.add(RecoveryAction(recovery_id=case.id, actor_id=current.id, action=payload.action, from_status=old_status, to_status=case.status))
    db.commit(); db.refresh(case)
    return _claim_dict(claim, include_result=(current.id == claim.reviewer_id))
