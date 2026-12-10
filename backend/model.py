from __future__ import annotations

import hashlib
import json
import random
import time
from typing import Literal

import numpy as np
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from scipy.integrate import solve_ivp

from .defaults import (
    STATE_NAMES, FACTOR_NAMES, RADAR_LIMITS, SYSTEM4_NAMES, SYSTEM4_FACTORS,
    SYSTEM4_RADAR_LIMITS, SYSTEM4_PROFILES, SYSTEM4_ARGUMENTS, additive_cubic_source, polynomial,
    presets, rounded_coefficients, system4, system4_cubic, system4_profile, table_case,
)
from .expressions import Expression, ModelError
from .notation import (
    additive_cubic_coefficients, equation_fields, equation_tex, polynomial_coefficients,
    power_sum_polynomial, system4_equation_tex, to_tex,
)


class SimulationConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    name: str = Field(default="Пользовательский сценарий", max_length=100)
    initial: list[float] = Field(min_length=11, max_length=13)
    scales: list[float] = Field(min_length=11, max_length=13)
    radar_limits: list[float] = Field(
        default_factory=lambda data: (SYSTEM4_RADAR_LIMITS if len(data['initial']) == 13 else RADAR_LIMITS).copy(),
        min_length=11, max_length=13,
    )
    factors: list[str] = Field(min_length=7, max_length=8)
    plus: list[str] = Field(min_length=11, max_length=13)
    minus: list[str] = Field(min_length=11, max_length=13)
    single_input_cubics: Literal[True] | None = None
    power_sum_cubics: Literal[True] | None = None
    additive_cubics: Literal[True] | None = None
    method: Literal["DOP853", "RK45", "Radau"] = "DOP853"
    rtol: float = Field(default=1e-8, ge=1e-12, le=1e-3)
    atol: float = Field(default=1e-10, ge=1e-14, le=1e-4)
    samples: int = Field(default=401, ge=41, le=2001)
    t_end: float = Field(default=1, gt=0, le=2)

    @property
    def is_system4(self):
        return len(self.initial) == 13

    @property
    def variables(self):
        return {"t"} | {f"X{i+1}" for i in range(len(self.initial))} | {f"F{i+1}" for i in range(len(self.factors))}

    @model_validator(mode='after')
    def consistent_dimensions(self):
        n = len(self.initial)
        if (n, len(self.factors)) not in {(11, 7), (13, 8)} or any(
            len(values) != n for values in (self.scales, self.plus, self.minus, self.radar_limits)
        ):
            raise ValueError("Таблица 1 требует 11 состояний и 7 факторов, система (4) — 13 состояний и 8 факторов")
        cubic_forms = sum(bool(flag) for flag in (self.single_input_cubics, self.power_sum_cubics, self.additive_cubics))
        if cubic_forms and not self.is_system4:
            raise ValueError("Кубический пример относится к системе (4)")
        if cubic_forms > 1:
            raise ValueError("Выберите один вид кубического примера для системы (4)")
        return self

    @field_validator("scales")
    @classmethod
    def positive_scales(cls, values):
        if any(not 1e-8 <= x <= 1e8 for x in values):
            raise ValueError("Делители S должны лежать между 1e-8 и 1e8")
        return values

    @field_validator("radar_limits")
    @classmethod
    def positive_radar_limits(cls, values):
        if any(not 1e-9 <= x <= 1e8 for x in values):
            raise ValueError("Пределы лепестков должны лежать между 1e-9 и 1e8")
        return values

    @field_validator("initial")
    @classmethod
    def bounded_initial(cls, values):
        if any(not 0 <= x <= 1e6 for x in values):
            raise ValueError("Начальные условия должны лежать между 0 и 1e6")
        return values


class Dynamics:
    def __init__(self, config: SimulationConfig, *, time_limit: float = 12):
        self.config = config
        self.factors = [Expression(x, {"t"}) for x in config.factors]
        names = config.variables
        self.plus = [Expression(x, names) for x in config.plus]
        self.minus = [Expression(x, names) for x in config.minus]
        if config.is_system4:
            self.check_system4()
        if config.additive_cubics:
            for i, factor in enumerate(self.factors, 1):
                if polynomial_coefficients(factor, 't') is None:
                    raise ModelError(f"F{i}: задайте полином по времени t степени до трёх")
        self.evaluations = 0
        self.deadline = time.monotonic() + time_limit
        self.components(0.0, np.array(config.initial))

    def check_system4(self):
        for i, (parts, arguments) in enumerate(zip(zip(self.plus, self.minus), SYSTEM4_ARGUMENTS), 1):
            for part, expected, sign in zip(parts, arguments, ('+', '−')):
                label = f"Система (4), f{i}{sign}"
                allowed = expected.split()
                if not allowed:
                    if part.dependencies or part({}) != 0:
                        raise ModelError(f"{label}: эта часть отсутствует на рисунке")
                    continue
                if self.config.single_input_cubics:
                    if (len(part.dependencies) != 1 or part.dependencies[0] not in allowed
                            or polynomial_coefficients(part, part.dependencies[0]) is None):
                        raise ModelError(f"{label}: задайте полином по одному из аргументов: {', '.join(allowed)}")
                elif set(part.dependencies) != set(allowed):
                    raise ModelError(f"{label}: аргументы по рисунку — {', '.join(allowed)}")
                elif self.config.additive_cubics and additive_cubic_coefficients(part, allowed) is None:
                    raise ModelError(f"{label}: задайте сумму одночленов до третьей степени по аргументам {', '.join(allowed)}")
                elif self.config.power_sum_cubics:
                    polynomial = (polynomial_coefficients(part, allowed[0]) if len(allowed) == 1
                                  else power_sum_polynomial(part))
                    if polynomial is None:
                        raise ModelError(f"{label}: задайте кубический полином по аргументам {', '.join(allowed)}")

    def components(self, t, y):
        factors = []
        for i, fn in enumerate(self.factors):
            try:
                v = fn({"t": float(t)})
                if v < 0:
                    raise ModelError("Отрицательное значение нормированного внешнего фактора")
                factors.append(v)
            except ModelError as exc:
                raise ModelError(f"F{i+1}, τ={t:.6g}: {exc}") from exc
        values = {"t": float(t), **{f"X{i+1}": float(x) for i, x in enumerate(y)},
                  **{f"F{i+1}": x for i, x in enumerate(factors)}}
        pp, mm = [], []
        for i, (plus, minus) in enumerate(zip(self.plus, self.minus)):
            try:
                p, m = plus(values), minus(values)
            except ModelError as exc:
                raise ModelError(f"X{i+1}, τ={t:.6g}: {exc}") from exc
            pp.append(p)
            mm.append(m)
        return np.array(pp), np.array(mm), np.array(factors)

    def rhs(self, t, y):
        self.evaluations += 1
        if self.evaluations > 150000 or time.monotonic() > self.deadline:
            raise ModelError("Превышен лимит расчёта; проверьте жёсткость, формулы и параметры нормирования")
        p, m, _ = self.components(t, y)
        dy = (p - m) / np.array(self.config.scales)
        if not np.all(np.isfinite(dy)) or np.max(np.abs(y)) > 1e8:
            raise ModelError("Решение неограниченно; проверьте параметры модели")
        return dy


def prepare_scenario(config: SimulationConfig):
    """Import into one of the two user-facing scenarios without fitting coefficients."""
    if config.power_sum_cubics or config.single_input_cubics:
        old = Dynamics(config)
        replacements = {}
        for column, kind in enumerate(('plus', 'minus')):
            expressions = []
            for part, signature in zip(getattr(old, kind), SYSTEM4_ARGUMENTS, strict=True):
                arguments = signature[column].split()
                if not arguments:
                    expressions.append('0')
                    continue
                size = len(arguments)
                if config.power_sum_cubics and size > 1:
                    a, b, c, d = power_sum_polynomial(part)['coefficients']
                    coefficients = [a]*size + [b]*size + [c]*size + [d]
                else:
                    name = part.dependencies[0]
                    a, b, c, d = polynomial_coefficients(part, name)
                    j = arguments.index(name)
                    coefficients = [0.] * (3 * size) + [d]
                    coefficients[j], coefficients[size+j], coefficients[2*size+j] = a, b, c
                expressions.append(additive_cubic_source(arguments, coefficients))
            replacements[kind] = expressions
        config = config.model_copy(update={
            **replacements, 'power_sum_cubics': None, 'single_input_cubics': None, 'additive_cubics': True,
        })
    elif config.is_system4 and not config.additive_cubics:
        raise ModelError('Для 13 состояний загрузите конфигурацию кубических зависимостей системы (4).')
    Dynamics(config)
    return config.model_dump(exclude_none=True)


def simulate(config: SimulationConfig, *, step_divisor: int = 100):
    started = time.perf_counter()
    # The refined verification reference uses ten times more integration steps.
    # Give that internal operation enough time in WebAssembly as well as native
    # Python; the RHS evaluation limit and all domain checks stay in force.
    dynamics = Dynamics(config, time_limit=60 if step_divisor > 100 else 12)
    # Include exact quarter endpoints independently of requested plot resolution.
    quarters = np.arange(1, 5) * config.t_end / 4
    times = np.unique(np.concatenate([np.linspace(0, config.t_end, config.samples), quarters]))
    # Very large cubic inputs can cause finite-time divergence. Capture a
    # genuinely integrated prefix before the solver encounters it.
    extreme = any(
        max(map(abs, polynomial_coefficients(factor, "t") or [0])) >= 100
        for factor in dynamics.factors
    )
    max_step = config.t_end / max(step_divisor, (1000 if config.is_system4 else 4000) if extreme else 0)
    stop_reason = None
    events = []
    if extreme:
        stop_level = max(5., 2 * max(config.initial))

        def stop_large_state(t, y):
            return stop_level - np.max(np.abs(y))

        stop_large_state.terminal = True
        stop_large_state.direction = -1
        events.append(stop_large_state)
        if not config.is_system4 and min(config.initial) > 0:
            # Stop before approaching the boundary of fractional powers or
            # denominators in the original analytical expressions.
            margin = min(.03, .5 * min(config.initial))

            def stop_near_zero(t, y):
                return np.min(y) - margin

            stop_near_zero.terminal = True
            stop_near_zero.direction = -1
            events.append(stop_near_zero)
    try:
        solution = solve_ivp(
            dynamics.rhs, (0, config.t_end), config.initial,
            method=config.method, t_eval=times,
            rtol=config.rtol, atol=config.atol,
            max_step=max_step,
            events=events or None, dense_output=extreme,
        )
    except (ValueError, FloatingPointError, OverflowError) as exc:
        if isinstance(exc, ModelError):
            raise
        raise ModelError(f"Численный метод не завершил расчёт: {exc}") from exc
    if solution.status == 1:
        event_index = next(i for i, values in enumerate(solution.t_events) if len(values))
        end = float(solution.t_events[event_index][0])
        stop_reason = "large_state" if event_index == 0 else "near_zero"
        quarters = np.arange(1, 5) * (end / 4)
        times = np.unique(np.concatenate([np.linspace(0, end, config.samples), quarters]))
        y = solution.sol(times).T
    elif not solution.success or solution.y.shape[1] != len(times):
        raise ModelError(f"Решатель не достиг конца интервала: {solution.message}")
    else:
        y = solution.y.T
    if not np.all(np.isfinite(y)):
        raise ModelError("Решение содержит нечисловые значения")
    components = [dynamics.components(t, v) for t, v in zip(times, y)]
    plus = np.array([x[0] for x in components])
    minus = np.array([x[1] for x in components])
    factors = np.array([x[2] for x in components])
    initial_values = {'t': 0., **{f'X{i}': float(x) for i, x in enumerate(y[0], 1)},
                      **{f'F{i}': float(x) for i, x in enumerate(factors[0], 1)}}
    scales = np.array(config.radar_limits)
    snapshots = [{"t": float(t), "values": y[np.argmin(abs(times-t))].tolist(),
                  "normalized": (y[np.argmin(abs(times-t))] / scales).tolist()} for t in quarters]
    warnings = ["Учебная агрегированная модель. Нет калибровки для объекта, вещества, физических единиц и реальных потерь."]
    if np.min(y) < -1e-8:
        warnings.append("Есть отрицательные характеристики: математическое решение получено, но сценарий физически недопустим. Значения не обрезаны.")
    alarm = 11 if config.is_system4 else 10
    if np.min(y[:, alarm]) < 0 or np.max(y[:, alarm]) > 1:
        warnings.append(f"X{alarm+1} выходит за 0…1. Эффективность оповещения за пределами шкалы.")
    fields = {'factors': [equation_fields(f) for f in dynamics.factors]}
    for column, kind in enumerate(('plus', 'minus')):
        fields[kind] = [equation_fields(part, initial_values,
                                       SYSTEM4_ARGUMENTS[i][column].split() if config.additive_cubics else None)
                        for i, part in enumerate(getattr(dynamics, kind))]
    if config.single_input_cubics:
        for index, arguments in enumerate(SYSTEM4_ARGUMENTS):
            for kind, expected in zip(('plus', 'minus'), arguments):
                field = fields[kind][index]
                fixed = {name: initial_values[name] for name in expected.split() if name != field['argument']}
                if fixed:
                    field['fixed_arguments'] = fixed
    payload = config.model_dump(exclude_none=True)
    fingerprint_payload = payload.copy()
    if config.radar_limits == RADAR_LIMITS:
        # Older scenario exports implied these display limits.
        del fingerprint_payload["radar_limits"]
    fingerprint = hashlib.sha256(json.dumps(fingerprint_payload, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    return {
        "config": payload, "fingerprint": fingerprint, "t": times.tolist(), "y": y.tolist(),
        "factors": factors.tolist(), "plus": plus.tolist(), "minus": minus.tolist(),
        "derivatives": ((plus - minus) / np.array(config.scales)).tolist(),
        "radar_scales": scales.tolist(), "quarters": snapshots,
        "stop_reason": stop_reason,
        "state_names": SYSTEM4_NAMES if config.is_system4 else STATE_NAMES,
        "factor_names": SYSTEM4_FACTORS if config.is_system4 else FACTOR_NAMES,
        "profile_indices": SYSTEM4_PROFILES if config.is_system4 else list(range(11)),
        "source_equations": [{"tex": system4_equation_tex(i, args), "has_minus": bool(args[1])}
                             for i, args in enumerate(SYSTEM4_ARGUMENTS, 1)] if config.is_system4 else None,
        "equations_tex": [equation_tex(i+1, p, m) for i, (p,m) in enumerate(zip(config.plus, config.minus))],
        "equation_fields": fields,
        "factors_tex": [to_tex(s) for s in config.factors],
        "dependencies": [{"target": f"X{i+1}", "sources": sorted(set(p.dependencies + m.dependencies))}
                         for i, (p, m) in enumerate(zip(dynamics.plus, dynamics.minus))],
        "warnings": warnings,
        "diagnostics": {"method": config.method, "rtol": config.rtol, "atol": config.atol,
                        "nfev": int(solution.nfev), "njev": int(solution.njev),
                        "samples": len(times), "max_step": max_step,
                        "elapsed_ms": (time.perf_counter() - started) * 1000,
                        "scipy_success": bool(solution.success)},
    }


def profile_spread(result):
    profiles = np.array([q['values'] for q in result['quarters']])[:, result['profile_indices']]
    unit = profiles / np.linalg.norm(profiles, axis=1, keepdims=True)
    return float(np.linalg.norm(unit[:, None] - unit, axis=2).max())


def random_exceedance(config):
    """Generate a computed exceedance on the X5 axis against the current limits."""
    limit = config.radar_limits[4]
    baseline = system4_profile() if config.is_system4 else table_case()
    for _ in range(5):
        target = round(limit + max(.12, limit * .12) * random.uniform(1, 1.4), 3)
        if target > 1e6:
            break
        if config.is_system4:
            candidate = system4_profile(target - baseline['initial'][4])
        else:
            candidate = table_case()
            candidate['initial'] = [round(x * random.uniform(.97, 1.03), 4) for x in candidate['initial']]
            candidate['initial'][4] = target
        candidate.update(name='Случайный пример с превышением', radar_limits=config.radar_limits)
        checked = SimulationConfig(**candidate)
        try:
            result = simulate(checked)
        except ModelError:
            continue
        if (min(map(min, result['y'])) > 0 and profile_spread(result) < .30
                and all(q['values'][4] >= limit + .10 for q in result['quarters'])):
            return checked.model_dump(exclude_none=True)
    raise ModelError('При заданных пределах не удалось подобрать пример с превышением и близкими профилями.')


def random_similar_profiles(config):
    for _ in range(5):
        if config.is_system4:
            candidate = system4_profile(round(random.uniform(-.04, .04), 3))
        else:
            candidate = table_case()
            candidate['initial'] = [round(x * random.uniform(.97, 1.03), 4) for x in candidate['initial']]
        candidate.update(name='Случайный пример с похожими лепестками', radar_limits=config.radar_limits)
        checked = SimulationConfig(**candidate)
        try:
            result = simulate(checked)
        except ModelError:
            continue
        if min(map(min, result['y'])) > 0 and profile_spread(result) < .23:
            return checked.model_dump(exclude_none=True)
    raise ModelError('Не удалось подобрать пример с похожими лепестками. Нажмите кнопку ещё раз.')


def random_scenario(use_system4=False, cubic=False):
    """Sample near the corresponding example and accept solved in-range trajectories."""
    fitted = use_system4 and cubic
    for _ in range(5):
        candidate = (system4_cubic() if cubic else system4()) if use_system4 else presets()[0]
        candidate["name"] = ("Система (4) · случайный кубический пример" if cubic else
                             "Система (4) · случайный пример" if use_system4 else "Случайный учебный пример")
        if not fitted:
            candidate["initial"] = [round(x * random.uniform(.94, 1.06), 2) for x in candidate["initial"]]
            candidate["factors"] = [str(round(float(value) * random.uniform(.94, 1.06), 2))
                                    for value in candidate["factors"]]
        else:
            names = SimulationConfig(**candidate).variables
            parts = [(kind, index, source) for kind in ("plus", "minus", "factors")
                     for index, source in enumerate(candidate[kind]) if source != '0']
            # Small, sparse edits keep the fitted classroom trajectories in range.
            for kind, index, source in random.sample(parts, 3):
                arguments = SYSTEM4_ARGUMENTS[index][0 if kind == 'plus' else 1].split() if kind != 'factors' else []
                fields = equation_fields(Expression(source, names), additive_arguments=arguments)
                coefficients = fields['coefficients']
                slot = random.randrange(len(coefficients))
                coefficients[slot] += random.choice((-.01, .01))
                coefficients = rounded_coefficients(coefficients)
                candidate[kind][index] = (additive_cubic_source(arguments, coefficients)
                                          if arguments else polynomial('t', *coefficients))
        config = SimulationConfig(**candidate)
        try:
            result = simulate(config)
        except ModelError:
            continue
        trajectories = np.asarray(result["y"])
        if not np.all((trajectories >= 0) & (trajectories <= config.radar_limits)):
            continue
        if fitted:
            profiles = trajectories[:, SYSTEM4_PROFILES]
            chord = profiles[0] + np.asarray(result["t"])[:, None] / config.t_end * (profiles[-1] - profiles[0])
            if np.any(np.max(np.abs(profiles - chord), axis=0) < .05 * np.ptp(profiles)):
                continue
        return config.model_dump(exclude_none=True)
    raise ModelError("Не удалось подобрать пример в пределах шкал. Нажмите кнопку ещё раз.")
