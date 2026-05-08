from datetime import datetime
from typing import List, Literal, Optional

from pydantic import BaseModel, Field, validator


class Ingredient(BaseModel):
    name: str
    quantity: int = Field(gt=0)
    unit: str


class Recipe(BaseModel):
    id: str
    name: str
    difficulty: int = Field(ge=1, le=5)
    type: Literal["荤菜", "素菜", "荤素"]
    ingredients: List[Ingredient]


class MealRecord(BaseModel):
    recipe_ids: List[str]
    total_difficulty: int = Field(ge=0)


class MealHistoryEntry(BaseModel):
    date: str
    lunch: Optional[MealRecord] = None
    dinner: Optional[MealRecord] = None

    @validator("date")
    def _date_iso(cls, v: str) -> str:
        try:
            datetime.strptime(v, "%Y-%m-%d")
        except ValueError as e:
            raise ValueError(f"date must be YYYY-MM-DD, got {v!r}") from e
        return v
