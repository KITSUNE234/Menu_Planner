import json
import tkinter as tk
from datetime import date, timedelta
from pathlib import Path
from tkinter import ttk

from repository import MealHistoryRepository, RecipeRepository
from scheduler import (
    PlannerConfig, SLOT_LABEL, WeekPlan, load_config, plan_to_history_entries, plan_week,
    replan_slot, save_config,
)
from shopping import build_shopping_list, format_sources

DATA_DIR = Path(__file__).parent / "data"
REQUEST_FILE = DATA_DIR / "week_request.json"
CONFIG_FILE = DATA_DIR / "config.json"
WEEKDAY_CN = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]


def next_monday(today: date) -> date:
    delta = (0 - today.weekday()) % 7
    return today + timedelta(days=delta or 7)


def load_request() -> dict:
    if REQUEST_FILE.exists():
        try:
            data = json.loads(REQUEST_FILE.read_text(encoding="utf-8"))
            if "lunch" in data and "dinner" in data:
                return data
        except json.JSONDecodeError:
            pass
    return {"lunch": [True] * 7, "dinner": [True] * 7}


def save_request(data: dict) -> None:
    REQUEST_FILE.parent.mkdir(parents=True, exist_ok=True)
    REQUEST_FILE.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


class MealPlannerGUI:
    def __init__(self, root: tk.Tk):
        self.root = root
        root.title("排餐计划")
        root.option_add("*Font", "{Microsoft YaHei} 10")

        self.start = next_monday(date.today())
        self.recipes_repo = RecipeRepository(DATA_DIR / "recipes.json")
        self.history_repo = MealHistoryRepository(DATA_DIR / "meal_history.json")
        self.lookup = {r.id: r for r in self.recipes_repo.list_all()}

        request = load_request()
        self.lunch_vars = [tk.BooleanVar(value=request["lunch"][i]) for i in range(7)]
        self.dinner_vars = [tk.BooleanVar(value=request["dinner"][i]) for i in range(7)]

        self.config = load_config(CONFIG_FILE)
        self.weekday_lunch_var = tk.IntVar(value=self.config.weekday_lunch_cap)
        self.weekday_dinner_var = tk.IntVar(value=self.config.weekday_dinner_cap)
        self.weekend_lunch_var = tk.IntVar(value=self.config.weekend_lunch_cap)
        self.weekend_dinner_var = tk.IntVar(value=self.config.weekend_dinner_cap)
        self.max_dishes_var = tk.IntVar(value=self.config.max_dishes_per_meal)
        self.no_repeat_var = tk.IntVar(value=self.config.no_repeat_within_days)
        self.require_meat_var = tk.BooleanVar(value=self.config.require_meat)

        self.last_plan: WeekPlan | None = None
        self._meal_buttons: list[tk.Button] = []
        self._build_ui()

    def _build_ui(self) -> None:
        end = self.start + timedelta(days=6)
        title = tk.Label(
            self.root,
            text=f"下周菜单：{self.start.strftime('%Y-%m-%d')} (周一) ~ {end.strftime('%Y-%m-%d')} (周日)",
            font=("Microsoft YaHei", 12, "bold"),
        )
        title.grid(row=0, column=0, columnspan=5, padx=12, pady=(12, 6))

        hint = tk.Label(self.root, text="勾选需要排餐的顿，点击\"开始排餐\"。", fg="#666")
        hint.grid(row=1, column=0, columnspan=5, pady=(0, 8))

        self._build_config_panel(row=2)

        tk.Label(self.root, text="星期", width=8).grid(row=3, column=0)
        tk.Label(self.root, text="日期", width=12).grid(row=3, column=1)
        tk.Label(self.root, text="午餐", width=8).grid(row=3, column=2)
        tk.Label(self.root, text="晚餐", width=8).grid(row=3, column=3)
        ttk.Separator(self.root, orient="horizontal").grid(
            row=4, column=0, columnspan=5, sticky="ew", padx=8
        )

        for i in range(7):
            day = self.start + timedelta(days=i)
            tk.Label(self.root, text=WEEKDAY_CN[i]).grid(row=5 + i, column=0, padx=5, pady=2)
            tk.Label(self.root, text=day.strftime("%m/%d")).grid(row=5 + i, column=1, pady=2)
            tk.Checkbutton(self.root, variable=self.lunch_vars[i]).grid(row=5 + i, column=2, pady=2)
            tk.Checkbutton(self.root, variable=self.dinner_vars[i]).grid(row=5 + i, column=3, pady=2)

        btn_frame = tk.Frame(self.root)
        btn_frame.grid(row=12, column=0, columnspan=5, pady=(10, 4))
        tk.Button(btn_frame, text="全选", command=self._select_all, width=8).pack(side=tk.LEFT, padx=4)
        tk.Button(btn_frame, text="全不选", command=self._select_none, width=8).pack(side=tk.LEFT, padx=4)
        tk.Button(btn_frame, text="开始排餐", command=self.run_plan, width=12,
                  bg="#4a90e2", fg="white").pack(side=tk.LEFT, padx=4)

        post_frame = tk.Frame(self.root)
        post_frame.grid(row=13, column=0, columnspan=5, pady=(0, 10))
        self.confirm_btn = tk.Button(
            post_frame, text="确认本周菜单（写入历史）",
            command=self.confirm_plan, width=24, state=tk.DISABLED,
        )
        self.confirm_btn.pack(side=tk.LEFT, padx=4)
        self.shopping_btn = tk.Button(
            post_frame, text="生成采购清单",
            command=self.show_shopping_list, width=14, state=tk.DISABLED,
        )
        self.shopping_btn.pack(side=tk.LEFT, padx=4)

        ttk.Separator(self.root, orient="horizontal").grid(
            row=14, column=0, columnspan=5, sticky="ew", padx=8
        )

        self.result_text = tk.Text(
            self.root, width=70, height=22, font=("Consolas", 10),
            wrap=tk.WORD, padx=8, pady=8,
        )
        self.result_text.grid(row=15, column=0, columnspan=5, padx=12, pady=12)
        self.result_text.insert(tk.END, "（点击\"开始排餐\"后结果显示在这里）")
        self.result_text.config(state=tk.DISABLED)

    def _build_config_panel(self, row: int) -> None:
        frame = tk.LabelFrame(self.root, text="排餐参数", padx=8, pady=6)
        frame.grid(row=row, column=0, columnspan=5, padx=12, pady=4, sticky="ew")

        r1 = tk.Frame(frame)
        r1.pack(fill="x", pady=2)
        tk.Label(r1, text="工作日难度上限：午餐≤").pack(side="left")
        tk.Spinbox(r1, from_=1, to=15, width=3, textvariable=self.weekday_lunch_var).pack(side="left")
        tk.Label(r1, text="  晚餐≤").pack(side="left")
        tk.Spinbox(r1, from_=1, to=15, width=3, textvariable=self.weekday_dinner_var).pack(side="left")
        tk.Label(r1, text="     周末难度上限：午餐≤").pack(side="left")
        tk.Spinbox(r1, from_=1, to=15, width=3, textvariable=self.weekend_lunch_var).pack(side="left")
        tk.Label(r1, text="  晚餐≤").pack(side="left")
        tk.Spinbox(r1, from_=1, to=15, width=3, textvariable=self.weekend_dinner_var).pack(side="left")

        r2 = tk.Frame(frame)
        r2.pack(fill="x", pady=2)
        tk.Label(r2, text="每顿最多").pack(side="left")
        tk.Spinbox(r2, from_=1, to=5, width=3, textvariable=self.max_dishes_var).pack(side="left")
        tk.Label(r2, text="道菜      过去").pack(side="left")
        tk.Spinbox(r2, from_=0, to=14, width=3, textvariable=self.no_repeat_var).pack(side="left")
        tk.Label(r2, text="天不重复      ").pack(side="left")
        tk.Checkbutton(r2, text="必须含荤", variable=self.require_meat_var).pack(side="left")

    def _select_all(self) -> None:
        for v in self.lunch_vars + self.dinner_vars:
            v.set(True)

    def _select_none(self) -> None:
        for v in self.lunch_vars + self.dinner_vars:
            v.set(False)

    def run_plan(self) -> None:
        request = {
            "lunch": [v.get() for v in self.lunch_vars],
            "dinner": [v.get() for v in self.dinner_vars],
        }
        save_request(request)

        requested = set()
        for i in range(7):
            if request["lunch"][i]:
                requested.add((i, "lunch"))
            if request["dinner"][i]:
                requested.add((i, "dinner"))

        if not requested:
            self._write_result("（一顿都没勾选，没什么好排的）")
            return

        try:
            config = PlannerConfig(
                weekday_lunch_cap=self.weekday_lunch_var.get(),
                weekday_dinner_cap=self.weekday_dinner_var.get(),
                weekend_lunch_cap=self.weekend_lunch_var.get(),
                weekend_dinner_cap=self.weekend_dinner_var.get(),
                max_dishes_per_meal=self.max_dishes_var.get(),
                no_repeat_within_days=self.no_repeat_var.get(),
                require_meat=self.require_meat_var.get(),
            )
        except (tk.TclError, ValueError) as e:
            self._write_result(f"参数错误：{e}")
            return

        self.config = config
        save_config(config, CONFIG_FILE)

        plan = plan_week(
            self.start,
            self.recipes_repo.list_all(),
            self.history_repo,
            config,
            requested_slots=requested,
        )
        self.last_plan = plan
        self.confirm_btn.config(state=tk.NORMAL)
        self.shopping_btn.config(state=tk.NORMAL)
        self._render_plan()

    def _render_plan(self) -> None:
        for btn in self._meal_buttons:
            btn.destroy()
        self._meal_buttons = []

        self.result_text.config(state=tk.NORMAL)
        self.result_text.delete("1.0", tk.END)

        plan = self.last_plan
        config = self.config
        if plan is None:
            self.result_text.insert(tk.END, "（点击\"开始排餐\"后结果显示在这里）")
            self.result_text.config(state=tk.DISABLED)
            return

        total = len(plan.requested_slots)
        solved = total - len(plan.failures)
        self.result_text.insert(tk.END, f"=== 排餐结果（{solved}/{total} 顿有解）===\n")
        self.result_text.insert(
            tk.END,
            f"配置: 工作日午{config.weekday_lunch_cap}/晚{config.weekday_dinner_cap}, "
            f"周末午{config.weekend_lunch_cap}/晚{config.weekend_dinner_cap}, "
            f"每顿至多{config.max_dishes_per_meal}道, "
            f"过去{config.no_repeat_within_days}天不重复\n\n",
        )

        for i, d in enumerate(plan.days):
            self.result_text.insert(tk.END, f"{d.date} {WEEKDAY_CN[i]}\n")
            for slot_key, label, meal in (
                ("lunch", "午餐", d.lunch),
                ("dinner", "晚餐", d.dinner),
            ):
                if (i, slot_key) not in plan.requested_slots:
                    self.result_text.insert(tk.END, f"  {label}：(未排)\n")
                    continue
                if meal is None:
                    self.result_text.insert(tk.END, f"  {label}：[无解 — 约束太紧或菜不够] ")
                else:
                    names = " + ".join(
                        f"{self.lookup[rid].name}"
                        f"(难度{self.lookup[rid].difficulty},{self.lookup[rid].type})"
                        for rid in meal.recipe_ids
                    )
                    self.result_text.insert(
                        tk.END,
                        f"  {label}：[{meal.total_difficulty}/{meal.difficulty_cap}] {names} ",
                    )
                btn = tk.Button(
                    self.result_text, text="重排",
                    cursor="hand2", padx=4, pady=0,
                    font=("Microsoft YaHei", 8),
                    command=lambda i=i, s=slot_key: self._reroll(i, s),
                )
                self.result_text.window_create(tk.END, window=btn)
                self._meal_buttons.append(btn)
                self.result_text.insert(tk.END, "\n")
            self.result_text.insert(tk.END, "\n")

        self.result_text.config(state=tk.DISABLED)

    def _reroll(self, day_idx: int, slot_key: str) -> None:
        if self.last_plan is None:
            return
        new_meal = replan_slot(
            self.last_plan, day_idx, slot_key,
            self.recipes_repo.list_all(), self.history_repo, self.config,
        )
        day = self.last_plan.days[day_idx]
        if slot_key == "lunch":
            day.lunch = new_meal
        else:
            day.dinner = new_meal
        label = f"{day.date} {SLOT_LABEL[slot_key]}"
        if new_meal is None and label not in self.last_plan.failures:
            self.last_plan.failures.append(label)
        elif new_meal is not None and label in self.last_plan.failures:
            self.last_plan.failures.remove(label)
        self._render_plan()

    def _write_result(self, text: str) -> None:
        self.result_text.config(state=tk.NORMAL)
        self.result_text.delete("1.0", tk.END)
        self.result_text.insert(tk.END, text)
        self.result_text.config(state=tk.DISABLED)

    def _append_result(self, text: str) -> None:
        self.result_text.config(state=tk.NORMAL)
        self.result_text.insert(tk.END, text)
        self.result_text.config(state=tk.DISABLED)
        self.result_text.see(tk.END)

    def confirm_plan(self) -> None:
        if self.last_plan is None:
            return
        entries = plan_to_history_entries(self.last_plan)
        for entry in entries:
            self.history_repo.add_or_update(entry)
        self.history_repo.save()
        self._append_result(
            f"\n--- 已写入 {len(entries)} 天到 meal_history.json "
            f"（下次排餐会避开过去 {self.config.no_repeat_within_days} 天吃过的） ---\n"
        )

    def show_shopping_list(self) -> None:
        if self.last_plan is None:
            return
        items = build_shopping_list(self.last_plan, self.recipes_repo.list_all())
        if not items:
            self._append_result("\n--- 采购清单：空（没有任何菜被排上） ---\n")
            return
        lines = [f"\n=== 采购清单（{len(items)} 项）==="]
        for item in items:
            lines.append(
                f"  {item.name}：{item.quantity}{item.unit}"
                f"   ← {format_sources(item.sources)}"
            )
        self._append_result("\n".join(lines) + "\n")


def main() -> None:
    root = tk.Tk()
    MealPlannerGUI(root)
    root.mainloop()


if __name__ == "__main__":
    main()
