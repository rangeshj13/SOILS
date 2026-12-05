from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import AuthUser, check_owner, current_user
from app.models import Feedback, Message
from app.schemas import FeedbackIn

router = APIRouter(tags=["feedback"])


@router.post("/feedback", status_code=204)
def give_feedback(body: FeedbackIn, db: Session = Depends(get_db), user: AuthUser | None = Depends(current_user)):
    msg = db.get(Message, body.message_id)
    if not msg or msg.role != "assistant":
        raise HTTPException(status_code=404, detail="Answer not found")
    check_owner(msg.conversation.farmer, user)
    existing = db.execute(select(Feedback).where(Feedback.message_id == msg.id)).scalar_one_or_none()
    if existing:  # one rating per answer; a second tap changes it
        existing.rating = body.rating
        existing.comment = body.comment
    else:
        db.add(Feedback(message_id=msg.id, rating=body.rating, comment=body.comment))
    db.commit()
