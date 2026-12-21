from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form, Query, status
from sqlalchemy.orm import Session
from sqlalchemy import or_, desc
from datetime import datetime
from app.utils.time import utc_now
from typing import Optional, List
import math

from app.database.session import get_db
from app.models.item import Item
from app.models.user import User
from app.models.match import Match
from app.schemas.item import ItemPublicResponse, PaginatedItemsResponse
from app.utils.security import get_current_user, get_optional_current_user
from app.utils.image_utils import save_and_resize_image
from app.services.matching_service import MatchingService

router = APIRouter(prefix="/api/items", tags=["Items"])
matching_service = MatchingService()

def item_to_public_dict(item: Item) -> dict:
    return {
        "id": item.id,
        "user_id": item.user_id,
        "type": item.type,
        "title": item.title,
        "description": item.description,
        "category": item.category,
        "image_path": item.image_path,
        "campus_location": item.campus_location,
        "location_details": item.location_details,
        "location": item.campus_location,
        "hostel_block": item.location_details,
        "date_time": item.date_time,
        "status": item.status,
        "created_at": item.created_at,
        "owner_name": item.owner.full_name if item.owner else "Campus Member"
    }

@router.get("", response_model=PaginatedItemsResponse)
def browse_items(
    type: Optional[str] = Query(None, description="ALL, LOST, or FOUND"),
    search: Optional[str] = Query(None),
    hostel: Optional[str] = Query(None),
    location: Optional[str] = Query(None),
    category: Optional[str] = Query(None),
    status_filter: Optional[str] = Query(None),
    page: int = Query(1, ge=1),
    limit: int = Query(12, ge=1, le=50),
    db: Session = Depends(get_db)
):
    query = db.query(Item)

    if type and type.upper() in ("LOST", "FOUND"):
        query = query.filter(Item.type == type.upper())

    if search:
        term = f"%{search.strip()}%"
        query = query.filter(or_(Item.title.ilike(term), Item.description.ilike(term), Item.campus_location.ilike(term)))

    if hostel:
        query = query.filter(Item.location_details.ilike(f"%{hostel.strip()}%"))
    if location:
        query = query.filter(Item.campus_location.ilike(f"%{location.strip()}%"))
    if category:
        query = query.filter(Item.category.ilike(category.strip()))

    if status_filter:
        query = query.filter(Item.status == status_filter)

    total = query.count()
    pages = math.ceil(total / limit) if total > 0 else 1
    offset = (page - 1) * limit
    items = query.order_by(desc(Item.created_at)).offset(offset).limit(limit).all()

    return {
        "items": [item_to_public_dict(item) for item in items],
        "total": total,
        "page": page,
        "limit": limit,
        "pages": pages
    }

@router.get("/me/reports")
def get_my_reports(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    lost_items = db.query(Item).filter(Item.user_id == current_user.id, Item.type == "LOST", Item.status != "RESOLVED").order_by(desc(Item.created_at)).all()
    found_items = db.query(Item).filter(Item.user_id == current_user.id, Item.type == "FOUND", Item.status != "RESOLVED").order_by(desc(Item.created_at)).all()
    resolved_items = db.query(Item).filter(Item.user_id == current_user.id, Item.status == "RESOLVED").order_by(desc(Item.created_at)).all()

    return {
        "lost": [item_to_public_dict(it) for it in lost_items],
        "found": [item_to_public_dict(it) for it in found_items],
        "resolved": [item_to_public_dict(it) for it in resolved_items]
    }

@router.post("/lost", status_code=status.HTTP_201_CREATED)
def report_lost_item(
    title: str = Form(...),
    description: str = Form(...),
    category: Optional[str] = Form(None),
    campus_location: str = Form(...),
    location_details: Optional[str] = Form(None),
    date_str: Optional[str] = Form(None),
    image: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    image_rel_path = save_and_resize_image(image)

    dt = utc_now()
    if date_str:
        try:
            dt = datetime.fromisoformat(date_str.replace("Z", "+00:00")).replace(tzinfo=None)
        except ValueError:
            raise HTTPException(status_code=422, detail="date_str must be a valid ISO date or datetime")

    item = Item(
        user_id=current_user.id,
        type="LOST",
        title=title.strip(),
        description=description.strip(),
        category=category.strip() if category and category.strip() else None,
        image_path=image_rel_path,
        campus_location=campus_location.strip(),
        location_details=location_details.strip() if location_details else None,
        date_time=dt,
        status="SEARCHING"
    )
    db.add(item)
    db.commit()
    db.refresh(item)

    # Trigger AI embedding + FAISS Search
    new_matches = matching_service.process_new_item(item, db)

    return {
        "item": item_to_public_dict(item),
        "matches_count": len(new_matches),
        "message": "Lost item reported successfully." + (f" {len(new_matches)} possible match(es) identified!" if new_matches else "")
    }

@router.post("/found", status_code=status.HTTP_201_CREATED)
def report_found_item(
    title: str = Form(...),
    description: str = Form(...),
    category: Optional[str] = Form(None),
    campus_location: str = Form(...),
    location_details: Optional[str] = Form(None),
    date_str: Optional[str] = Form(None),
    image: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    image_rel_path = save_and_resize_image(image)

    dt = utc_now()
    if date_str:
        try:
            dt = datetime.fromisoformat(date_str.replace("Z", "+00:00")).replace(tzinfo=None)
        except ValueError:
            raise HTTPException(status_code=422, detail="date_str must be a valid ISO date or datetime")

    item = Item(
        user_id=current_user.id,
        type="FOUND",
        title=title.strip(),
        description=description.strip(),
        category=category.strip() if category and category.strip() else None,
        image_path=image_rel_path,
        campus_location=campus_location.strip(),
        location_details=location_details.strip() if location_details else None,
        date_time=dt,
        status="SEARCHING"
    )
    db.add(item)
    db.commit()
    db.refresh(item)

    # Trigger AI embedding + FAISS Search
    new_matches = matching_service.process_new_item(item, db)

    return {
        "item": item_to_public_dict(item),
        "matches_count": len(new_matches),
        "message": "Found item reported successfully." + (f" {len(new_matches)} possible match(es) identified!" if new_matches else "")
    }

@router.get("/{id}", response_model=ItemPublicResponse)
def get_item_details(id: int, db: Session = Depends(get_db)):
    item = db.query(Item).filter(Item.id == id).first()
    if not item:
        raise HTTPException(status_code=404, detail="Item not found.")
    return item_to_public_dict(item)

@router.put("/{id}")
def update_item(
    id: int,
    title: Optional[str] = None,
    description: Optional[str] = None,
    category: Optional[str] = None,
    campus_location: Optional[str] = None,
    location_details: Optional[str] = None,
    status: Optional[str] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    item = db.query(Item).filter(Item.id == id).first()
    if not item:
        raise HTTPException(status_code=404, detail="Item not found.")
    if item.user_id != current_user.id:
        raise HTTPException(status_code=403, detail="You do not have permission to modify this item.")

    if title: item.title = title.strip()
    if description: item.description = description.strip()
    if category is not None: item.category = category.strip() or None
    if campus_location: item.campus_location = campus_location.strip()
    if location_details is not None: item.location_details = location_details.strip()
    if status and status in ("SEARCHING", "POSSIBLE_MATCH", "MATCHED", "RESOLVED"):
        item.status = status

    db.commit()
    db.refresh(item)
    return item_to_public_dict(item)

@router.delete("/{id}")
def delete_item(
    id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    item = db.query(Item).filter(Item.id == id).first()
    if not item:
        raise HTTPException(status_code=404, detail="Item not found.")
    if item.user_id != current_user.id:
        raise HTTPException(status_code=403, detail="You do not have permission to delete this item.")

    db.delete(item)
    db.commit()
    return {"message": "Item deleted successfully."}
