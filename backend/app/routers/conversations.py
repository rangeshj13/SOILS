from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import AuthUser, check_owner, current_user
from app.models import Conversation
from app.schemas import ConversationOut

router = APIRouter(prefix="/conversations", tags=["conversations"])


@router.get("/{conversation_id}", response_model=ConversationOut)
def read_conversation(
    conversation_id: str, db: Session = Depends(get_db), user: AuthUser | None = Depends(current_user)
):
    conv = db.get(Conversation, conversation_id)
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found")
    check_owner(conv.farmer, user)
    return conv
