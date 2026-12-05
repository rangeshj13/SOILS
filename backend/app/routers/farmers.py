from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import AuthUser, current_user, owned_farmer
from app.models import Conversation, Farmer
from app.schemas import ConversationSummary, FarmerCreate, FarmerOut, FarmerUpdate

router = APIRouter(prefix="/farmers", tags=["farmers"])


def _clean_crops(crops: list[str]) -> list[str]:
    return list(dict.fromkeys(c.strip().lower() for c in crops if c.strip()))


@router.post("", response_model=FarmerOut, status_code=201)
def create_farmer(
    body: FarmerCreate, response: Response, db: Session = Depends(get_db),
    user: AuthUser | None = Depends(current_user),
):
    data = body.model_dump()
    data["crops"] = _clean_crops(body.crops)
    if user:
        # One profile per login: signing up again on a new phone updates the existing profile.
        data["phone"] = user.phone
        existing = db.execute(select(Farmer).where(Farmer.auth_user_id == user.id)).scalar_one_or_none()
        if existing:
            for field, value in data.items():
                setattr(existing, field, value)
            db.commit()
            response.status_code = 200
            return existing
    elif data.get("phone"):
        data["phone"] = None  # an unverified phone number is never stored
    farmer = Farmer(**data, auth_user_id=user.id if user else None)
    db.add(farmer)
    db.commit()
    return farmer


@router.get("/me", response_model=FarmerOut)
def read_me(db: Session = Depends(get_db), user: AuthUser | None = Depends(current_user)):
    """The profile of the logged-in user (404 if they haven't finished setup yet)."""
    if not user:
        raise HTTPException(status_code=401, detail="Please log in")
    farmer = db.execute(select(Farmer).where(Farmer.auth_user_id == user.id)).scalar_one_or_none()
    if not farmer:
        raise HTTPException(status_code=404, detail="Farmer not found")
    return farmer


@router.get("/{farmer_id}", response_model=FarmerOut)
def read_farmer(farmer_id: str, db: Session = Depends(get_db), user: AuthUser | None = Depends(current_user)):
    return owned_farmer(db, farmer_id, user)


@router.patch("/{farmer_id}", response_model=FarmerOut)
def update_farmer(
    farmer_id: str, body: FarmerUpdate, db: Session = Depends(get_db),
    user: AuthUser | None = Depends(current_user),
):
    farmer = owned_farmer(db, farmer_id, user)
    for field, value in body.model_dump(exclude_unset=True).items():
        if field == "crops" and value is not None:
            value = _clean_crops(value)
        setattr(farmer, field, value)
    db.commit()
    return farmer


@router.get("/{farmer_id}/conversations", response_model=list[ConversationSummary])
def list_conversations(
    farmer_id: str, db: Session = Depends(get_db), user: AuthUser | None = Depends(current_user)
):
    owned_farmer(db, farmer_id, user)
    stmt = (
        select(Conversation)
        .where(Conversation.farmer_id == farmer_id)
        .order_by(Conversation.created_at.desc())
        .limit(50)
    )
    return db.execute(stmt).scalars().all()
