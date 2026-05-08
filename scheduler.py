import itertools
import json
import random
from dataclasses import asdict, dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import List, Optional, Set, Tuple

from models import MealHistoryEntry, MealRecord, Recipe
from repository import MealHistoryRepository

MEAT_TYPES = {"荤菜", "荤素"}
SLOT_LABEL = {"lunch": "午餐", "dinner": "晚餐"}
ALL_SLOTS = {(i, slot) for i in range(7) for slot in ("lunch", "dinner")}


@dataclass
class PlannerConfig:
    weekday_lunch_cap: int = 3
    weekday_dinner_cap: int = 4
    weekend_lunch_cap: int = 4
    weekend_dinner_cap: int = 5
    max_dishes_per_meal: int = 3
    no_repeat_within_days: int = 3
    require_meat: bool = True
    seed: Optional[int] = None


@dataclass
class MealSlotPlan:
    slot: str
    recipe_ids: List[str]
    total_difficulty: int
    difficulty_cap: int


@dataclass
class DayPlan:
    date: str
    weekday: int
    lunch: Optional[MealSlotPlan] = None
    dinner: Optional[MealSlotPlan] = None


@dataclass
class WeekPlan:
    days: List[DayPlan] = field(default_factory=list)
    failures: List[str] = field(default_factory=list)
    requested_slots: Set[Tuple[int, str]] = field(default_factory=set)


def _difficulty_cap(d: date, slot: str, config: PlannerConfig) -> int:
    is_weekend = d.weekday() >= 5
    if slot == "lunch":
        return config.weekend_lunch_cap if is_weekend else config.weekday_lunch_cap
    return config.weekend_dinner_cap if is_weekend else config.weekday_dinner_cap


def _excluded_ids(
    target: date,
    history: MealHistoryRepository,
    so_far: List[DayPlan],
    no_repeat_days: int,
) -> Set[str]:
    excluded: Set[str] = set()
    if no_repeat_days <= 0:
        return excluded
    cutoff = target - timedelta(days=no_repeat_days)
    for entry in history.list_all():
        d = date.fromisoformat(entry.date)
        if cutoff <= d < target:
            if entry.lunch:
                excluded.update(entry.lunch.recipe_ids)
            if entry.dinner:
                excluded.update(entry.dinner.recipe_ids)
    for day in so_far:
        d = date.fromisoformat(day.date)
        if cutoff <= d < target:
            if day.lunch:
                excluded.update(day.lunch.recipe_ids)
            if day.dinner:
                excluded.update(day.dinner.recipe_ids)
    return excluded


def _plan_meal(
    target: date,
    slot: str,
    candidates: List[Recipe],
    config: PlannerConfig,
    rng: random.Random,
) -> Optional[MealSlotPlan]:
    cap = _difficulty_cap(target, slot, config)
    for size in range(config.max_dishes_per_meal, 0, -1):
        valid = []
        for combo in itertools.combinations(candidates, size):
            total = sum(r.difficulty for r in combo)
            if total > cap:
                continue
            if config.require_meat and not any(r.type in MEAT_TYPES for r in combo):
                continue
            valid.append((combo, total))
        if valid:
            combo, total = rng.choice(valid)
            return MealSlotPlan(
                slot=slot,
                recipe_ids=[r.id for r in combo],
                total_difficulty=total,
                difficulty_cap=cap,
            )
    return None


def plan_week(
    start: date,
    recipes: List[Recipe],
    history: MealHistoryRepository,
    config: PlannerConfig,
    requested_slots: Optional[Set[Tuple[int, str]]] = None,
) -> WeekPlan:
    rng = random.Random(config.seed)
    if requested_slots is None:
        requested_slots = set(ALL_SLOTS)
    plan = WeekPlan(requested_slots=set(requested_slots))

    for i in range(7):
        d = start + timedelta(days=i)
        day = DayPlan(date=d.isoformat(), weekday=d.weekday())

        if (i, "lunch") in requested_slots:
            excluded = _excluded_ids(d, history, plan.days, config.no_repeat_within_days)
            candidates = [r for r in recipes if r.id not in excluded]
            day.lunch = _plan_meal(d, "lunch", candidates, config, rng)
            if day.lunch is None:
                plan.failures.append(f"{d.isoformat()} 午餐")

        if (i, "dinner") in requested_slots:
            excluded = _excluded_ids(d, history, plan.days, config.no_repeat_within_days)
            if day.lunch:
                excluded = excluded | set(day.lunch.recipe_ids)
            candidates = [r for r in recipes if r.id not in excluded]
            day.dinner = _plan_meal(d, "dinner", candidates, config, rng)
            if day.dinner is None:
                plan.failures.append(f"{d.isoformat()} 晚餐")

        plan.days.append(day)
    return plan


def _to_meal_record(slot_plan) -> Optional[MealRecord]:
    if slot_plan is None:
        return None
    return MealRecord(
        recipe_ids=list(slot_plan.recipe_ids),
        total_difficulty=slot_plan.total_difficulty,
    )


def replan_slot(
    plan: WeekPlan,
    day_idx: int,
    slot: str,
    recipes: List[Recipe],
    history: MealHistoryRepository,
    config: PlannerConfig,
) -> Optional[MealSlotPlan]:
    rng = random.Random(config.seed)
    day = plan.days[day_idx]
    target = date.fromisoformat(day.date)

    excluded: Set[str] = set()
    no_repeat = config.no_repeat_within_days
    if no_repeat > 0:
        cutoff_past = target - timedelta(days=no_repeat)
        for entry in history.list_all():
            d = date.fromisoformat(entry.date)
            if cutoff_past <= d < target:
                if entry.lunch:
                    excluded.update(entry.lunch.recipe_ids)
                if entry.dinner:
                    excluded.update(entry.dinner.recipe_ids)
        for j, other_day in enumerate(plan.days):
            if j == day_idx:
                continue
            other_date = date.fromisoformat(other_day.date)
            if abs((other_date - target).days) < no_repeat:
                if other_day.lunch:
                    excluded.update(other_day.lunch.recipe_ids)
                if other_day.dinner:
                    excluded.update(other_day.dinner.recipe_ids)

    other_meal = day.dinner if slot == "lunch" else day.lunch
    if other_meal:
        excluded.update(other_meal.recipe_ids)

    current = day.lunch if slot == "lunch" else day.dinner
    current_ids = set(current.recipe_ids) if current else set()

    candidates_strict = [r for r in recipes if r.id not in excluded and r.id not in current_ids]
    result = _plan_meal(target, slot, candidates_strict, config, rng)
    if result is not None:
        return result

    candidates = [r for r in recipes if r.id not in excluded]
    return _plan_meal(target, slot, candidates, config, rng)


def plan_to_history_entries(plan: WeekPlan) -> List[MealHistoryEntry]:
    entries = []
    for day in plan.days:
        if day.lunch is None and day.dinner is None:
            continue
        entries.append(MealHistoryEntry(
            date=day.date,
            lunch=_to_meal_record(day.lunch),
            dinner=_to_meal_record(day.dinner),
        ))
    return entries


def save_plan(plan: WeekPlan, path: Path) -> None:
    data = {
        "days": [
            {
                "date": d.date,
                "weekday": d.weekday,
                "lunch": asdict(d.lunch) if d.lunch else None,
                "dinner": asdict(d.dinner) if d.dinner else None,
            }
            for d in plan.days
        ],
        "failures": list(plan.failures),
        "requested_slots": [list(s) for s in plan.requested_slots],
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def load_plan(path: Path) -> Optional[WeekPlan]:
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        days = [
            DayPlan(
                date=d["date"],
                weekday=d["weekday"],
                lunch=MealSlotPlan(**d["lunch"]) if d["lunch"] else None,
                dinner=MealSlotPlan(**d["dinner"]) if d["dinner"] else None,
            )
            for d in data["days"]
        ]
        return WeekPlan(
            days=days,
            failures=list(data.get("failures", [])),
            requested_slots={(s[0], s[1]) for s in data.get("requested_slots", [])},
        )
    except (json.JSONDecodeError, KeyError, TypeError):
        return None


def load_config(path: Path) -> PlannerConfig:
    if not path.exists():
        return PlannerConfig()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        valid = {
            k: v for k, v in data.items()
            if k in PlannerConfig.__dataclass_fields__
        }
        return PlannerConfig(**valid)
    except (json.JSONDecodeError, TypeError, ValueError):
        return PlannerConfig()


def save_config(config: PlannerConfig, path: Path) -> None:
    data = asdict(config)
    data.pop("seed", None)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
