from datetime import date
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field


class ClientIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    contact: str = ""


class StageIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    hours: float = Field(ge=0, le=500)


class StagePatch(BaseModel):
    title: str | None = Field(None, min_length=1, max_length=200)
    hours: float | None = Field(None, ge=0, le=500)
    status: Literal["todo", "done"] | None = None


class StageOut(StageIn):
    model_config = ConfigDict(from_attributes=True)
    id: int
    position: int
    status: str


class OrderIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    brief: str = ""
    client_id: int | None = None
    deadline: date | None = None
    rate: int = Field(1000, ge=0, le=100000)


class OrderPatch(BaseModel):
    title: str | None = Field(None, min_length=1, max_length=200)
    brief: str | None = None
    client_id: int | None = None
    deadline: date | None = None
    rate: int | None = Field(None, ge=0, le=100000)
    status: Literal["new", "in_progress", "delivered", "paid"] | None = None


class OrderOut(BaseModel):
    id: int
    title: str
    brief: str
    client_id: int | None
    deadline: date | None
    rate: int
    status: str
    stages: list[StageOut]
    total_hours: float
    price: int


class AIAnalysis(BaseModel):
    stages: list[StageIn] = Field(min_length=1, max_length=15)
    risks: list[str] = []
    questions: list[str] = []
    reply_draft: str = ""