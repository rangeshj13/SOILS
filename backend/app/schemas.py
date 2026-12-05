"""Pydantic request and response models."""
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Language = Literal["en", "ta", "hi"]


class FarmerCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    language: Language = "en"
    district: str | None = Field(default=None, max_length=100)
    lat: float | None = Field(default=None, ge=-90, le=90)
    lon: float | None = Field(default=None, ge=-180, le=180)
    crops: list[str] = Field(default_factory=list, max_length=20)
    phone: str | None = Field(default=None, max_length=20)


class FarmerUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    language: Language | None = None
    district: str | None = None
    lat: float | None = Field(default=None, ge=-90, le=90)
    lon: float | None = Field(default=None, ge=-180, le=180)
    crops: list[str] | None = None


class FarmerOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    name: str
    language: str
    district: str | None
    lat: float | None
    lon: float | None
    crops: list[str]
    created_at: datetime


class Source(BaseModel):
    title: str
    page: int | None = None
    snippet: str = ""
    score: float | None = None


class MessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    role: str
    content: str
    sources: list[Source] = []
    model: str | None = None
    latency_ms: int | None = None
    cache_hit: bool = False
    created_at: datetime


class ConversationSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    title: str
    created_at: datetime


class ConversationOut(ConversationSummary):
    messages: list[MessageOut]


class AskRequest(BaseModel):
    farmer_id: str
    question: str = Field(min_length=1, max_length=2000)
    conversation_id: str | None = None
    client_id: str | None = Field(default=None, max_length=64)


class DiagnosisOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    label: str
    confidence: float
    top_k: list[dict]
    model: str
    low_confidence: bool
    demo: bool = False
    advice: str
    original_kb: int
    stored_kb: int


class FeedbackIn(BaseModel):
    message_id: str
    rating: Literal[1, -1]
    comment: str | None = Field(default=None, max_length=1000)


class WeatherDay(BaseModel):
    date: str
    temp_max: float | None
    temp_min: float | None
    rain_mm: float | None
    wind_max_kmh: float | None


class WeatherAdvice(BaseModel):
    title: str
    detail: str
    kind: Literal["rain", "wind", "heat", "info"]


class WeatherOut(BaseModel):
    location: str
    days: list[WeatherDay]
    advice: list[WeatherAdvice]
    updated_at: datetime
    cached: bool


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    title: str
    status: str
    chunk_count: int
    page_count: int = 0
    error: str | None = None
    created_at: datetime
