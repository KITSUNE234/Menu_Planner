import json
import sys
from datetime import date, timedelta
from pathlib import Path
from typing import Dict

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from repository import MealHistoryRepository, RecipeRepository
from scheduler import (
    PlannerConfig, SLOT_LABEL, WeekPlan, load_config, load_plan,
    plan_to_history_entries, plan_week, replan_slot, save_config, save_plan,
)
from shopping import build_shopping_list, format_sources

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

BASE_DIR = Path(__file__).parent
DATA_DIR = BASE_DIR / "data"
CONFIG_FILE = DATA_DIR / "config.json"
REQUEST_FILE = DATA_DIR / "week_request.json"
PLAN_FILE = DATA_DIR / "last_plan.json"
WEEKDAY_CN = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]

app = FastAPI(title="排餐计划")
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))


def _next_monday(today: date) -> date:
    delta = (0 - today.weekday()) % 7
    return today + timedelta(days=delta or 7)


def _load_request() -> Dict[str, list]:
    if REQUEST_FILE.exists():
        try:
            data = json.loads(REQUEST_FILE.read_text(encoding="utf-8"))
            if "lunch" in data and "dinner" in data:
                return data
        except json.JSONDecodeError:
            pass
    return {"lunch": [True] * 7, "dinner": [True] * 7}


def _save_request(data: dict) -> None:
    REQUEST_FILE.parent.mkdir(parents=True, exist_ok=True)
    REQUEST_FILE.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def _recipes() -> list:
    return RecipeRepository(DATA_DIR / "recipes.json").list_all()


def _recipes_lookup() -> dict:
    return {r.id: r for r in _recipes()}


def _history() -> MealHistoryRepository:
    return MealHistoryRepository(DATA_DIR / "meal_history.json")


def _build_view(plan: WeekPlan, lookup: dict) -> dict:
    days = []
    for i, d in enumerate(plan.days):
        slots = []
        for slot_key, label, meal in (
            ("lunch", "午餐", d.lunch),
            ("dinner", "晚餐", d.dinner),
        ):
            requested = (i, slot_key) in plan.requested_slots
            entry = {
                "key": slot_key,
                "label": label,
                "requested": requested,
                "day_idx": i,
                "meal": None,
            }
            if requested and meal is not None:
                entry["meal"] = {
                    "total_difficulty": meal.total_difficulty,
                    "difficulty_cap": meal.difficulty_cap,
                    "dishes": [
                        {
                            "name": lookup[rid].name,
                            "difficulty": lookup[rid].difficulty,
                            "type": lookup[rid].type,
                        }
                        for rid in meal.recipe_ids
                    ],
                }
            slots.append(entry)
        days.append({
            "date": d.date,
            "weekday_cn": WEEKDAY_CN[i],
            "slots": slots,
        })
    return {
        "days": days,
        "total": len(plan.requested_slots),
        "solved": len(plan.requested_slots) - len(plan.failures),
    }


@app.get("/", response_class=HTMLResponse)
async def index(request: Request):
    start = _next_monday(date.today())
    end = start + timedelta(days=6)
    config = load_config(CONFIG_FILE)
    req = _load_request()
    plan = load_plan(PLAN_FILE)

    days_grid = []
    for i in range(7):
        d = start + timedelta(days=i)
        days_grid.append({
            "weekday_cn": WEEKDAY_CN[i],
            "date_short": d.strftime("%m/%d"),
            "lunch_checked": req["lunch"][i],
            "dinner_checked": req["dinner"][i],
        })

    plan_view = _build_view(plan, _recipes_lookup()) if plan else None

    return templates.TemplateResponse("index.html", {
        "request": request,
        "start": start.isoformat(),
        "end": end.isoformat(),
        "config": config,
        "days_grid": days_grid,
        "plan_view": plan_view,
    })


@app.post("/plan", response_class=HTMLResponse)
async def post_plan(request: Request):
    form = await request.form()

    try:
        config = PlannerConfig(
            weekday_lunch_cap=int(form.get("weekday_lunch_cap", 3)),
            weekday_dinner_cap=int(form.get("weekday_dinner_cap", 4)),
            weekend_lunch_cap=int(form.get("weekend_lunch_cap", 4)),
            weekend_dinner_cap=int(form.get("weekend_dinner_cap", 5)),
            max_dishes_per_meal=int(form.get("max_dishes_per_meal", 3)),
            no_repeat_within_days=int(form.get("no_repeat_within_days", 3)),
            require_meat=form.get("require_meat") is not None,
        )
    except (ValueError, TypeError) as e:
        return HTMLResponse(
            f"<div class='bg-red-50 border border-red-200 rounded p-3 text-sm text-red-800'>参数错误：{e}</div>"
        )

    save_config(config, CONFIG_FILE)

    req_lunch = [f"lunch_{i}" in form for i in range(7)]
    req_dinner = [f"dinner_{i}" in form for i in range(7)]
    _save_request({"lunch": req_lunch, "dinner": req_dinner})

    requested = set()
    for i in range(7):
        if req_lunch[i]:
            requested.add((i, "lunch"))
        if req_dinner[i]:
            requested.add((i, "dinner"))

    if not requested:
        return HTMLResponse(
            "<div class='bg-yellow-50 border border-yellow-200 rounded p-3 text-sm text-yellow-800'>"
            "一顿都没勾选，没什么好排的</div>"
        )

    start = _next_monday(date.today())
    plan = plan_week(start, _recipes(), _history(), config, requested_slots=requested)
    save_plan(plan, PLAN_FILE)

    plan_view = _build_view(plan, _recipes_lookup())
    return templates.TemplateResponse("_plan.html", {
        "request": request, "plan_view": plan_view, "config": config,
    })


@app.post("/reroll/{day_idx}/{slot}", response_class=HTMLResponse)
async def post_reroll(day_idx: int, slot: str, request: Request):
    if slot not in ("lunch", "dinner"):
        raise HTTPException(400, "Invalid slot")
    plan = load_plan(PLAN_FILE)
    if plan is None or not (0 <= day_idx < len(plan.days)):
        raise HTTPException(404, "No plan to reroll")
    config = load_config(CONFIG_FILE)

    new_meal = replan_slot(plan, day_idx, slot, _recipes(), _history(), config)
    day = plan.days[day_idx]
    if slot == "lunch":
        day.lunch = new_meal
    else:
        day.dinner = new_meal
    label = f"{day.date} {SLOT_LABEL[slot]}"
    if new_meal is None and label not in plan.failures:
        plan.failures.append(label)
    elif new_meal is not None and label in plan.failures:
        plan.failures.remove(label)

    save_plan(plan, PLAN_FILE)
    plan_view = _build_view(plan, _recipes_lookup())
    return templates.TemplateResponse("_plan.html", {
        "request": request, "plan_view": plan_view, "config": config,
    })


@app.post("/confirm", response_class=HTMLResponse)
async def post_confirm():
    plan = load_plan(PLAN_FILE)
    if plan is None:
        return HTMLResponse(
            "<div class='bg-red-50 border border-red-200 rounded p-3 text-sm text-red-800'>没有可确认的菜单</div>"
        )
    history = _history()
    entries = plan_to_history_entries(plan)
    for entry in entries:
        history.add_or_update(entry)
    history.save()
    return HTMLResponse(
        f"<div class='bg-green-50 border border-green-200 rounded p-3 text-sm text-green-800'>"
        f"已写入 {len(entries)} 天到 meal_history.json，下次排餐会避开这些菜</div>"
    )


@app.post("/shopping", response_class=HTMLResponse)
async def post_shopping(request: Request):
    plan = load_plan(PLAN_FILE)
    if plan is None:
        return HTMLResponse(
            "<div class='bg-red-50 border border-red-200 rounded p-3 text-sm text-red-800'>请先排餐</div>"
        )
    items = build_shopping_list(plan, _recipes())
    if not items:
        return HTMLResponse(
            "<div class='bg-gray-50 border border-gray-200 rounded p-3 text-sm'>采购清单：空（没有任何菜被排上）</div>"
        )
    items_view = [
        {
            "name": item.name,
            "quantity": item.quantity,
            "unit": item.unit,
            "sources": format_sources(item.sources),
        }
        for item in items
    ]
    return templates.TemplateResponse("_shopping.html", {
        "request": request, "items": items_view,
    })


def main():
    import uvicorn
    uvicorn.run("app:app", host="0.0.0.0", port=8000, reload=False)


if __name__ == "__main__":
    main()
