import asyncio

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import AuthUser, current_user, owned_farmer, require_rate_limit
from app.models import Diagnosis
from app.schemas import DiagnosisOut
from app.services import diagnosis as dx

router = APIRouter(tags=["diagnose"])


@router.post("/diagnose", response_model=DiagnosisOut)
async def diagnose(
    farmer_id: str = Form(...),
    crop: str | None = Form(default=None),
    image: UploadFile = File(...),
    db: Session = Depends(get_db),
    user: AuthUser | None = Depends(current_user),
):
    farmer = owned_farmer(db, farmer_id, user)
    require_rate_limit(f"dx:{farmer.id}")
    raw = await image.read()
    try:
        path, stored = dx.save_image(raw)
    except dx.BadImage as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    result = await asyncio.to_thread(dx.predict, path, crop)
    row = Diagnosis(
        farmer_id=farmer.id, image_path=path, crop=crop, label=result["label"],
        confidence=result["confidence"], top_k=result["top_k"], model=result["model"],
    )
    db.add(row)
    db.commit()
    return DiagnosisOut(
        id=row.id, label=row.label, confidence=row.confidence, top_k=row.top_k, model=row.model,
        low_confidence=row.confidence < dx.LOW_CONFIDENCE,
        demo=row.model == "demo",
        advice=dx.advice(row.label, row.confidence, result.get("unsupported_crop")),
        original_kb=round(len(raw) / 1024), stored_kb=round(stored / 1024),
    )


@router.get("/diagnose/crops")
def diagnose_crops():
    """Crops the photo check knows (empty while the demo model is in use)."""
    return {"crops": dx.supported_crop_names(), "aliases": dx.supported_crops(),
            "model_ready": dx.get_model() is not None}
