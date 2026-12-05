import httpx
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.config import settings
from app.db import get_db
from app.deps import AuthUser, current_user, owned_farmer
from app.schemas import WeatherOut
from app.services.weather import advice_for, fetch_forecast

router = APIRouter(prefix="/weather", tags=["weather"])


@router.get("/advice", response_model=WeatherOut)
async def weather_advice(farmer_id: str, db: Session = Depends(get_db), user: AuthUser | None = Depends(current_user)):
    farmer = owned_farmer(db, farmer_id, user)
    lat = farmer.lat if farmer.lat is not None else settings.default_lat
    lon = farmer.lon if farmer.lon is not None else settings.default_lon
    try:
        days, updated, cached = await fetch_forecast(lat, lon)
    except (httpx.HTTPError, KeyError) as exc:
        raise HTTPException(status_code=503, detail="Weather service is not reachable right now") from exc
    return WeatherOut(
        location=farmer.district or "Your farm",
        days=days,
        advice=advice_for(days),
        updated_at=updated,
        cached=cached,
    )
