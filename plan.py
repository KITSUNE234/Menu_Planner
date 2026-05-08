import sys
from datetime import date
from pathlib import Path

from repository import MealHistoryRepository, RecipeRepository
from scheduler import PlannerConfig, WeekPlan, plan_week

sys.stdout.reconfigure(encoding="utf-8")

DATA_DIR = Path(__file__).parent / "data"
WEEKDAY_CN = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]


def render(plan: WeekPlan, recipe_lookup: dict) -> None:
    total_slots = len(plan.days) * 2
    solved = total_slots - len(plan.failures)
    print(f"=== 排餐结果（{solved}/{total_slots} 顿有解）===")
    for d in plan.days:
        print(f"\n{d.date} {WEEKDAY_CN[d.weekday]}")
        for label, meal in (("午餐", d.lunch), ("晚餐", d.dinner)):
            if meal is None:
                print(f"  {label} [无解]")
                continue
            names = " + ".join(
                f"{recipe_lookup[rid].name}({recipe_lookup[rid].difficulty},{recipe_lookup[rid].type})"
                for rid in meal.recipe_ids
            )
            print(f"  {label} [{meal.total_difficulty}/{meal.difficulty_cap}]: {names}")


def main() -> None:
    recipes = RecipeRepository(DATA_DIR / "recipes.json")
    history = MealHistoryRepository(DATA_DIR / "meal_history.json")

    config = PlannerConfig(seed=42)
    start = date.today()

    print(
        f"配置: 工作日午餐≤{config.weekday_lunch_cap} 晚餐≤{config.weekday_dinner_cap} | "
        f"周末午餐≤{config.weekend_lunch_cap} 晚餐≤{config.weekend_dinner_cap} | "
        f"每顿至多 {config.max_dishes_per_meal} 道 | "
        f"过去 {config.no_repeat_within_days} 天不重复 | "
        f"必须含荤={config.require_meat}"
    )
    plan = plan_week(start, recipes.list_all(), history, config)
    lookup = {r.id: r for r in recipes.list_all()}
    render(plan, lookup)


if __name__ == "__main__":
    main()
