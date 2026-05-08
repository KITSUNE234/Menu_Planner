from collections import Counter
from dataclasses import dataclass
from typing import Dict, List, Tuple

from models import Recipe
from scheduler import WeekPlan


@dataclass
class ShoppingItem:
    name: str
    quantity: int
    unit: str
    sources: Counter  # recipe name -> count of times it appears in plan


def build_shopping_list(
    plan: WeekPlan,
    recipes: List[Recipe],
) -> List[ShoppingItem]:
    lookup = {r.id: r for r in recipes}
    agg: Dict[Tuple[str, str], Dict] = {}
    for day in plan.days:
        for meal in (day.lunch, day.dinner):
            if meal is None:
                continue
            for rid in meal.recipe_ids:
                recipe = lookup[rid]
                for ing in recipe.ingredients:
                    key = (ing.name, ing.unit)
                    bucket = agg.setdefault(
                        key, {"quantity": 0, "sources": Counter()}
                    )
                    bucket["quantity"] += ing.quantity
                    bucket["sources"][recipe.name] += 1
    return [
        ShoppingItem(
            name=name,
            quantity=data["quantity"],
            unit=unit,
            sources=data["sources"],
        )
        for (name, unit), data in sorted(agg.items())
    ]


def format_sources(sources: Counter) -> str:
    parts = []
    for name, count in sources.items():
        parts.append(f"{name}×{count}" if count > 1 else name)
    return ", ".join(parts)
