import sys
from pathlib import Path

from pydantic import ValidationError

sys.stdout.reconfigure(encoding="utf-8")

from models import Ingredient, MealHistoryEntry, Recipe
from repository import MealHistoryRepository, RecipeRepository

DATA_DIR = Path(__file__).parent / "data"


def main() -> None:
    recipes = RecipeRepository(DATA_DIR / "recipes.json")
    history = MealHistoryRepository(DATA_DIR / "meal_history.json")

    print(f"=== 加载: {len(recipes.list_all())} 个菜谱 ===")
    for r in recipes.list_all():
        ing = "、".join(f"{i.name}{i.quantity}{i.unit}" for i in r.ingredients)
        print(f"  [{r.id}] {r.name}  难度{r.difficulty} | {r.type} | {ing}")
    print(f"\n=== 历史排餐记录: {len(history.list_all())} 条 ===")

    print("\n=== 校验测试 ===")
    cases = [
        ("difficulty 越界 (10)", lambda: Recipe(
            id="bad", name="x", difficulty=10, type="荤菜", ingredients=[])),
        ("type 非法值 (海鲜)", lambda: Recipe(
            id="bad", name="x", difficulty=2, type="海鲜", ingredients=[])),
        ("quantity <= 0", lambda: Ingredient(name="盐", quantity=0, unit="g")),
        ("date 格式错", lambda: MealHistoryEntry(date="2026/05/07")),
    ]
    for label, build in cases:
        try:
            build()
            print(f"  [FAIL] {label} 没被拦下")
        except ValidationError as e:
            msg = e.errors()[0]["msg"]
            print(f"  [OK]   {label}  ->  {msg}")

    print("\n=== 增删改查回路测试 ===")
    new_id = recipes.next_id()
    recipes.add(Recipe(
        id=new_id,
        name="蒜蓉西兰花",
        difficulty=1,
        type="素菜",
        ingredients=[
            Ingredient(name="西兰花", quantity=1, unit="个"),
            Ingredient(name="蒜", quantity=4, unit="瓣"),
        ],
    ))
    recipes.save()
    reloaded = RecipeRepository(DATA_DIR / "recipes.json")
    assert reloaded.get(new_id) is not None, "新增菜谱未持久化"
    assert reloaded.get(new_id).name == "蒜蓉西兰花"
    print(f"  [OK]   新增 {new_id} -> 重新加载后存在")

    reloaded.delete(new_id)
    reloaded.save()
    assert RecipeRepository(DATA_DIR / "recipes.json").get(new_id) is None
    print(f"  [OK]   删除 {new_id} -> 重新加载后已消失")

    print("\n全部通过。")


if __name__ == "__main__":
    main()
