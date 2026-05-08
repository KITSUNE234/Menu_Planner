import json
from pathlib import Path
from typing import Dict, List, Optional

from models import MealHistoryEntry, Recipe


def _read_json(path: Path) -> list:
    if not path.exists():
        return []
    text = path.read_text(encoding="utf-8").strip()
    if not text:
        return []
    return json.loads(text)


def _write_json(path: Path, data: list) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


class RecipeRepository:
    def __init__(self, path: Path):
        self.path = path
        self._recipes: Dict[str, Recipe] = {}
        self.load()

    def load(self) -> None:
        self._recipes = {r["id"]: Recipe(**r) for r in _read_json(self.path)}

    def save(self) -> None:
        _write_json(self.path, [r.dict() for r in self._recipes.values()])

    def get(self, recipe_id: str) -> Optional[Recipe]:
        return self._recipes.get(recipe_id)

    def list_all(self) -> List[Recipe]:
        return list(self._recipes.values())

    def add(self, recipe: Recipe) -> None:
        if recipe.id in self._recipes:
            raise ValueError(f"Recipe id {recipe.id!r} already exists")
        self._recipes[recipe.id] = recipe

    def update(self, recipe: Recipe) -> None:
        if recipe.id not in self._recipes:
            raise KeyError(f"Recipe id {recipe.id!r} not found")
        self._recipes[recipe.id] = recipe

    def delete(self, recipe_id: str) -> None:
        if recipe_id not in self._recipes:
            raise KeyError(f"Recipe id {recipe_id!r} not found")
        del self._recipes[recipe_id]

    def next_id(self) -> str:
        nums = [
            int(rid[1:])
            for rid in self._recipes
            if rid.startswith("r") and rid[1:].isdigit()
        ]
        return f"r{(max(nums) + 1) if nums else 1:03d}"


class MealHistoryRepository:
    def __init__(self, path: Path):
        self.path = path
        self._entries: List[MealHistoryEntry] = []
        self.load()

    def load(self) -> None:
        self._entries = [MealHistoryEntry(**e) for e in _read_json(self.path)]

    def save(self) -> None:
        _write_json(self.path, [e.dict() for e in self._entries])

    def list_all(self) -> List[MealHistoryEntry]:
        return list(self._entries)

    def add(self, entry: MealHistoryEntry) -> None:
        self._entries.append(entry)

    def add_or_update(self, entry: MealHistoryEntry) -> None:
        for i, existing in enumerate(self._entries):
            if existing.date == entry.date:
                self._entries[i] = entry
                return
        self._entries.append(entry)
        self._entries.sort(key=lambda e: e.date)

    def clear(self) -> None:
        self._entries.clear()
