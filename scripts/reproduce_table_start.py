"""Compare the original and current Table 1 starting examples with production SciPy."""

import argparse
import csv
import json
from pathlib import Path
import sys

import matplotlib
import numpy as np

matplotlib.use("Agg")
from matplotlib import pyplot as plt

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.defaults import BASE, table_case
from backend.model import SimulationConfig, simulate
from backend.verification import verify


def departure(result):
    t = np.asarray(result["t"])[:, None]
    y = np.asarray(result["y"])
    chord = y[0] + (y[-1] - y[0]) * (t - t[0]) / (t[-1] - t[0])
    return np.max(np.abs(y - chord), axis=0)


def change_entry(config, field, index, value):
    column = config[field].copy()
    column[index] = value
    return {**config, field: column}


def study(output):
    current = table_case()
    configurations = [
        ("Постоянные факторы", BASE),
        ("Только F₇ по квадратичному закону", change_entry(BASE, "factors", 6, "0.6+0.4*t**2")),
        ("Порыв и прежнее начальное значение F₇", change_entry(current, "factors", 6, "0.6+0.4*t**2")),
        ("Порыв и позднее открытие убежищ", change_entry(current, "factors", 6, "0.35+0.65*t**3")),
        ("Усиление ветра без спада", change_entry(current, "factors", 2, "0.45+1.55*t**3")),
        ("Снижение X₁(0) до 0,60", change_entry(current, "initial", 0, 0.60)),
        ("Уменьшение S₃ на 25%", change_entry(current, "scales", 2, 0.000075)),
        ("Выбранные профили", current),
    ]
    results = [simulate(SimulationConfig(**config)) for _, config in configurations]
    before, after = results[0], results[-1]
    if any(result["t"] != before["t"] for result in results):
        raise ValueError("Для сравнения нужна одинаковая сетка времени")

    config = SimulationConfig(**current)
    precise = config.model_copy(update={"rtol": 1e-11, "atol": 1e-13})
    refined = simulate(precise, step_divisor=1000)
    dense = simulate(precise.model_copy(update={"samples": 2001}), step_divisor=1000)
    if any(not np.isfinite(dense[key]).all() for key in ("y", "factors", "plus", "minus", "derivatives")):
        raise ValueError("Уточнённый расчёт содержит нечисловые значения")
    states, factors = np.asarray(dense["y"]).T, np.asarray(dense["factors"]).T
    x1, _, x3, _, x5, x6, _, x8, _, x10, x11 = states
    f1, _, f3, f4, f5, f6, f7 = factors
    domain = {
        "F3*F4": f3 * f4, "F5": f5, "X1**2.9": x1 ** 2.9, "X1**2.1": x1 ** 2.1,
        "X10*X11*F7": x10 * x11 * f7, "F6": f6, "F1": f1,
        "X5+X6": x5 + x6, "X3*X8": x3 * x8, "X3*F6": x3 * f6,
    }
    minima = {expression: float(value.min()) for expression, value in domain.items()}
    limit_margin = float((np.asarray(config.radar_limits)[:, None] - states).min())
    if min(minima.values()) <= 0 or states.min() < 0 or limit_margin < 0 or x11.max() > 1:
        raise ValueError("Уточнённый расчёт вышел за допустимые значения")
    error = np.max(np.abs(np.asarray(after["y"]) - refined["y"]), axis=0)
    verification = verify(config)
    if not verification["passed"]:
        raise ValueError("Численная проверка выявила расхождение")

    differences = list(zip(departure(before), departure(after), strict=True))
    summary = {
        "experiments": [
            {"name": name, "config": result["config"], "delta": departure(result).tolist(),
             "final": result["y"][-1],
             "minimum_limit_margin": float((np.asarray(result["radar_scales"]) - result["y"]).min())}
            for (name, _), result in zip(configurations, results, strict=True)
        ],
        "samples": len(after["t"]),
        "dense_samples": len(dense["t"]),
        "per_state_error": error.tolist(),
        "maximum_error": float(error.max()),
        "minimum_state": float(states.min()),
        "minimum_limit_margin": limit_margin,
        "domain_minima": minima,
        "verification": verification,
    }
    output.mkdir(parents=True, exist_ok=True)
    for name, data in (("before", before), ("after", after), ("study", summary)):
        (output / f"table-{name}.json").write_text(
            json.dumps(data, ensure_ascii=False, allow_nan=False, indent=2), encoding="utf-8")
    with (output / "table-curvature.csv").open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.writer(file, delimiter=";")
        writer.writerow(["Характеристика", "Максимум до", "Максимум после", "Изменение"])
        for index, (old, new) in enumerate(differences, 1):
            writer.writerow([f"X{index}", old, new, new - old])
    comparison_plot(output, before, after)
    print(json.dumps({"maximum_error": summary["maximum_error"], "profile_departures": differences},
                     ensure_ascii=False))


def comparison_plot(output, before, after):
    labels = [
        "Испарение", "Ликвидация", "Площадь", "Подход облака", "Первичное облако",
        "Вторичное облако", "Госпитализация", "Техника", "Раствор", "Ресурсы", "Оповещение",
    ]
    colors = [
        "#245e55", "#b34429", "#4169b1", "#773d8a", "#956600", "#0b748b",
        "#a32763", "#557219", "#394658", "#aa5819", "#383284",
    ]
    fig, (left, right) = plt.subplots(1, 2, figsize=(12, 5), sharex=True, sharey=True)
    top = max(1, np.ceil(max(np.max(before["y"]), np.max(after["y"])) * 10 + 0.1) / 10)
    for axis, result, title in (
        (left, before, "Исходные постоянные факторы"),
        (right, after, "Новые профили факторов"),
    ):
        y = np.asarray(result["y"])
        for index, (label, color) in enumerate(zip(labels, colors, strict=True)):
            axis.plot(result["t"], y[:, index], color=color,
                      linewidth=2, label=rf"$X_{{{index + 1}}}$ {label}")
        axis.set_title(title, loc="left", fontsize=12, pad=9)
        axis.set(xlim=(0, 1), ylim=(0, top), xlabel="Модельное время τ")
        axis.spines[["top", "right"]].set_visible(False)
        axis.grid(axis="y", color="#dce2e0")
    left.set_ylabel("Относительные единицы")
    fig.legend(*left.get_legend_handles_labels(), loc="lower center", ncol=4, frameon=False, fontsize=9)
    fig.suptitle("Частный случай по таблице 1", x=0.065, ha="left", fontsize=15)
    fig.subplots_adjust(left=0.07, right=0.985, top=0.84, bottom=0.22, wspace=0.11)
    fig.savefig(output / "table-before-after.png", dpi=170)
    plt.close(fig)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    study(parser.parse_args().output)
