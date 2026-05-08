# Menu Planner

A personal-use weekly meal planner that auto-schedules dishes under difficulty constraints and generates a consolidated shopping list. Built for two people who cook at home, want to stop the daily "what should we eat" debate, and want to walk into the supermarket with a plan.

## Why

Deciding what to cook after a long workday is decision fatigue. Cooking should be the easy part: glance at the menu, grab the ingredients on the way home, get it done. This tool plans the whole week in seconds, respects how much energy you have on weekdays vs. weekends, and rolls every recipe's ingredients into one deduplicated shopping list grouped by source.

## Features

- **Per-meal scheduling** for lunch and dinner across 7 days, with separate difficulty caps for weekday vs weekend
- **Structural constraints**: each meal can be required to include at least one meat dish; max dishes per meal is configurable
- **No-repeat window**: dishes eaten in the past N days are automatically excluded
- **Skippable slots**: the GUI lets you uncheck specific lunches/dinners (e.g. "we eat out on Wednesday")
- **Shopping list generator**: aggregates ingredients across the week, merges by `(name, unit)`, with source attribution (`鸡蛋: 18个 ← 西红柿炒鸡蛋×2, 卤肉饭×2`)
- **History writeback**: confirmed weekly plans are saved to `meal_history.json`, so next week's plan automatically avoids the same dishes
- **Tkinter GUI** (stdlib, zero new dependencies) with persisted checkbox state and a live parameter panel

## Tech Stack

- Python 3.11+
- [Pydantic](https://docs.pydantic.dev/) v1 for data validation
- Tkinter (Python stdlib) for GUI
- JSON files for storage — no database

JSON storage is intentional: data is small (dozens of recipes), single-user, no concurrent writes, and the files are human-editable and easy to back up via git.

## Project Structure

```
Menu/
├── data/
│   ├── recipes.json          # the food library (42 recipes shipped)
│   ├── meal_history.json     # what was actually eaten (auto-generated)
│   ├── config.json           # planner parameters (auto-generated)
│   └── week_request.json     # GUI checkbox state (auto-generated)
├── models.py                 # Pydantic models: Recipe, Ingredient, MealHistoryEntry
├── repository.py             # CRUD + JSON persistence
├── scheduler.py              # PlannerConfig + plan_week algorithm + config IO
├── shopping.py               # ingredient aggregation across a plan
├── gui.py                    # Tkinter UI
├── plan.py                   # CLI entry point
├── demo.py                   # data-layer self-test
└── requirements.txt
```

## Setup

Requires Python 3.11+.

```bash
pip install -r requirements.txt
```

(only one dep: `pydantic>=1.10,<2.0`)

## Usage

### GUI (recommended)

```bash
python gui.py
```

1. Tweak parameters in the **排餐参数** panel at the top (difficulty caps, no-repeat days, max dishes per meal, require-meat toggle)
2. Check or uncheck the lunch/dinner slots you want planned
3. Click **开始排餐** to generate a plan
4. Click **生成采购清单** to see the consolidated shopping list appended below
5. Click **确认本周菜单** to write the plan into `meal_history.json` so the next plan avoids the same dishes

The GUI persists checkbox state and parameters between runs.

### CLI

```bash
python plan.py
```

Prints next week's plan to stdout using whatever config is in `data/config.json` (or defaults).

### Data layer self-test

```bash
python demo.py
```

Loads all recipes, exercises validation, and round-trips a CRUD operation.

## Data Model

```python
Recipe = {
  id: str            # "r001"
  name: str          # "西红柿炒鸡蛋"
  difficulty: int    # 1 (easy) .. 5 (hard)
  type: str          # "荤菜" (meat) | "素菜" (veg) | "荤素" (mixed)
  ingredients: [Ingredient]
}

Ingredient = {
  name: str
  quantity: int      # quantity is an int by design — units carry the precision
  unit: str          # "g", "个", "瓣", "片", "把", ...
}

MealHistoryEntry = {
  date: str                       # "YYYY-MM-DD"
  lunch: MealRecord | null
  dinner: MealRecord | null
}

MealRecord = {
  recipe_ids: [str]
  total_difficulty: int
}
```

## Algorithm

The scheduler enumerates `itertools.combinations` of recipes per meal slot, filtered by:

1. Sum of difficulties ≤ the slot's cap (weekday/weekend × lunch/dinner all configurable)
2. Optionally, at least one dish whose `type` is `荤菜` or `荤素`
3. None of the recipes used in the past N days (across both history and earlier slots in the current week)

Among valid combinations, it picks one uniformly at random. It prefers combinations of `max_dishes_per_meal` size and degrades to smaller combos only if none exist at the larger size. If no valid combination exists at any size, the slot is reported as failed without impacting other slots.

This is intentionally simple — no backtracking, no anti-monotony weighting, no diversity scoring. Adding those is on the roadmap but turned out to be unnecessary at the current scale (~40 recipes, 14 slots/week).

## Conventions

- **Pantry seasonings are not tracked** in recipes (salt, oil, soy sauce, vinegar, sugar, dried spices). Only ingredients you actively need to buy.
- **Aromatics are tracked** (scallions, ginger, garlic, fresh chilies) — these run out and need restocking.
- **Recipe IDs** are auto-generated as `r001`, `r002`, ... via `RecipeRepository.next_id()`.
- **Quantity is always an int**; the `unit` field carries the precision. `{"quantity": 500, "unit": "g"}` for items sold by weight.
- **Ingredient name normalization** is currently manual — be consistent across recipes (e.g. always 葱 not 小葱) so the shopping list aggregator can merge them.

## Roadmap

- Per-dish "swap" button in the GUI to re-roll a single slot without re-checking everything
- Ingredient name normalization warnings (catch `紫皮洋葱` vs `洋葱` style misses on load)
- Anti-monotony weighting so recently picked recipes get lower selection weight
- In-GUI recipe editor (currently `recipes.json` is hand-edited)
- Eventually: migration to FastAPI + web frontend (Tkinter is intentional MVP scope)

## Notes

- The GUI text and recipe data are in Simplified Chinese — this is a personal-use tool and the code wasn't designed for i18n
- Tested only on Windows 11 with Python 3.11 + Pydantic 1.10
- The `data/config.json`, `data/week_request.json`, and `data/meal_history.json` files are auto-generated and gitignored by default — delete them and the app falls back to sensible defaults

## License

MIT (see `LICENSE` if added) — feel free to fork and adapt to your own kitchen.
