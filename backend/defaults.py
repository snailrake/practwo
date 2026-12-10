"""Table 1 is transcribed from page 6 of the supplied assignment, not fitted data."""
import ast
from copy import deepcopy
from decimal import Decimal, ROUND_HALF_UP
import json
from pathlib import Path

from .expressions import Expression

STATE_NAMES = [
    "Время испарения", "Время ликвидации", "Площадь заражения",
    "Время подхода облака", "Поражённые первичным облаком",
    "Поражённые вторичным облаком", "Госпитализированные",
    "Поражённая техника", "Раствор для обеззараживания",
    "Силы и средства", "Эффективность оповещения",
]
FACTOR_NAMES = ["Объём выброса", "Персонал объекта", "Скорость ветра",
                "Температура воздуха", "Задержка оповещения", "Население", "Убежища"]
RADAR_LIMITS = [1, 1.25, 1, 1.25, 0.25, 0.75, 0.75, 1, 1, 0.5, 1]
SYSTEM4 = json.loads(Path(__file__).with_name("system4.json").read_text(encoding="utf-8"))
SYSTEM4_NAMES = SYSTEM4["state_names"]
SYSTEM4_FACTORS = SYSTEM4["factor_names"]
# The 11 named outputs in the assignment, in the numbering of system (4).
SYSTEM4_PROFILES = [0, 1, 2, 3, 4, 5, 7, 8, 9, 10, 11]
SYSTEM4_RADAR_LIMITS = RADAR_LIMITS[:6] + [0.75] + RADAR_LIMITS[6:] + [0.5]
SYSTEM4_ARGUMENTS = SYSTEM4["arguments"]
PLUS = [
    "0.0186*X2*F1**0.8",
    "0.085*X3*X7*X8*F1**0.8/F5",
    "-3.58e-6*F1**0.8*F3*F4/X1**2.9",
    "0.9*X1", "0.0145*F2/X1**2.1", "0.002*X2*F5*F6",
    "0.95*(X5+X6)**0.6*X10", "0.817*X3",
    "1.4*(X3*X8)**0.2", "0.052*sqrt(X3*F6)", "375.1*X10*F7/F6",
]
MINUS = [
    "0.01*X9*X10/(F3*F4)", "-0.95*X9*X10", "0",
    "-0.0322*F1**0.8*F3*F4", "0", "-0.606*X4/(X10*X11*F7)",
    "0", "-0.42*X9*X10", "0", "0", "-0.0018/F5",
]

BASE = {
    "name": "Базовый модельный пример",
    "initial": [0.7, 0.6, 0.8, 0.5, 0.1, 0.15, 0.08, 0.5, 0.4, 0.3, 0.45],
    "scales": [0.2, 1, 0.0001, 2, 1, 30, 1, 2, 4, 1, 500],
    "radar_limits": RADAR_LIMITS,
    "factors": ["0.8", "0.5", "0.8", "1.1", "0.6", "0.8", "0.6"],
    "plus": PLUS, "minus": MINUS,
    "method": "DOP853", "rtol": 1e-8, "atol": 1e-10,
    "samples": 401, "t_end": 1.0,
}

# Each selected input enters its tabular expression as a separable power.
CUBIC_ARGUMENTS = {
    'plus': [('F1', .8), ('X3', 1), ('F3', 1), ('X1', 1), ('F2', 1), ('F6', 1),
             ('X10', 1), ('X3', 1), ('X3', .2), ('X3', .5), ('X10', 1)],
    'minus': [('X9', 1), ('X9', 1), None, ('F4', 1), None, ('F7', -1), None,
              ('X9', 1), None, None, ('F5', -1)],
}
def rounded_coefficients(coefficients):
    hundredth = Decimal('0.01')
    # Remove floating-point noise around half-cent ties before rounding.
    return [
        Decimal(f'{value:.10g}').quantize(hundredth, rounding=ROUND_HALF_UP)
        for value in coefficients
    ]


def polynomial(argument, a, b, c, d):
    a, b, c, d = rounded_coefficients((a, b, c, d))
    return f'({a})*{argument}**3+({b})*{argument}**2+({c})*{argument}+({d})'


def additive_cubic_source(arguments, coefficients):
    """Serialize coefficients in degree order, followed by the one constant."""
    count = len(arguments)
    terms = []
    for offset, power in enumerate((3, 2, 1)):
        for j, name in enumerate(arguments):
            value = coefficients[offset * count + j]
            if value:
                basis = f'{name}**{power}' if power > 1 else name
                terms.append(f'({value})*{basis}')
            elif power == 1 and not (coefficients[j] or coefficients[count + j]):
                # Retain arguments in the editor when their three coefficients are zero.
                terms.append(f'0*{name}')
    if coefficients[-1]:
        terms.append(f'({coefficients[-1]})')
    return '+'.join(terms) or '0'


class UnitArgument(ast.NodeTransformer):
    def __init__(self, argument):
        self.argument = argument

    def visit_Name(self, node):
        return ast.Constant(1) if node.id == self.argument else node

    def visit_BinOp(self, node):
        self.generic_visit(node)
        if isinstance(node.op, (ast.Mult, ast.Div)) and isinstance(node.right, ast.Constant) and node.right.value == 1:
            return node.left
        if isinstance(node.op, ast.Mult) and isinstance(node.left, ast.Constant) and node.left.value == 1:
            return node.right
        return node


def cubic_part(source, argument, power, values):
    """Approximate the selected power and keep the other inputs live."""
    reference = values[argument]
    multiplier = ast.unparse(UnitArgument(argument).visit(ast.parse(source, mode='eval')))
    rest = Expression(multiplier, set(values))
    amplitude = reference**power
    if not rest.dependencies:
        amplitude *= rest({})
    # For z=x/x₀, the positive-power approximation has value 1 and slope p
    # at z=1. The reciprocal uses its third-order Taylor expansion at z=1.
    a, b, c, d = (-1, 4, -6, 4) if power == -1 else (2, power - 5, 4 - power, 0)
    cubic = polynomial(argument, amplitude * a / reference**3, amplitude * b / reference**2,
                       amplitude * c / reference, amplitude * d)
    return f'({cubic})*({multiplier})' if rest.dependencies else cubic


def presets():
    """Historical table configurations for comparison and numerical regression."""
    baseline = deepcopy(BASE)
    wind = deepcopy(BASE)
    wind.update(name="Нарастающий ветер")
    wind["factors"][2] = "0.8*(1+0.5*t)"
    alarm = deepcopy(BASE)
    alarm.update(name="Большая задержка оповещения")
    alarm["factors"][4] = "0.9"
    volume = deepcopy(BASE)
    volume.update(name="Больший объём выброса")
    volume["factors"][0] = "1.2"
    return [baseline, wind, alarm, volume]


def table_case():
    """A classroom experiment that keeps the right-hand sides of table 1."""
    config = deepcopy(BASE)
    config.update(
        name="Частный случай · учебный эксперимент",
        factors=[
            "0.8", "0.5-1.05*t**2+0.70*t**3", "0.8+6*t**2-6*t**3",
            "1.1", "0.6", "0.8-0.4*t**3", "0.35+1.95*t**2-1.3*t**3",
        ],
    )
    return config


def system4():
    """Assignment (4), with the corresponding analytical forms from the article.

    Tsvirkun et al., Caspian Journal, 2019, no. 1, system (2) and table 2,
    pp. 142, 144. Read X31^max as X3^max and use the k13+ value in row 13.
    The initial values, divisors, and constant factor profiles are lab inputs.
    """
    config = deepcopy(BASE)
    config.update(
        name="Система (4) · по рисунку задания",
        initial=[.7, .6, .8, .5, .1, .15, .05, .08, .5, .4, .3, .45, .1],
        scales=[.2, 1, .0001, 2, 1, 30, 1, 1, 2, 4, 1, 500, 1],
        radar_limits=SYSTEM4_RADAR_LIMITS.copy(),
        factors=BASE["factors"] + ["0.25"],
        plus=[
            "0.03*F1**0.8",
            "0.12*X3*(X7+X8)*X9*F1**0.8",
            "-2.2e-6*F1**0.8*F3*F4/X1**2.9",
            "1.1*X1", "0.03*F2/X1**2.1", "0.05*F5*F6",
            "0.7*(X5+X6)**0.6*X13", "0.25*(X5+X6)**0.7*X11*X13",
            "0.81*X3", "1.15*(X3*X9)**0.2", "0.06*sqrt(X3*F6)",
            "305.5*X11*F7/F6", "0.025*X3**0.5*F6*F8",
        ],
        minus=[
            "-0.05*X10*X11/(F3*F4)", "-0.31*X10*X11", "0",
            "-0.07*F1**0.8*F3*F4", "0", "0.08*X4/(X11*X12*F7)",
            "0", "0", "0.75*X10*X11", "0", "0", "-0.003/F5", "0",
        ],
    )
    return config


def preset_payload():
    return {
        "presets": presets(), "startup": startup(), "system4": system4(), "system4_cubic": system4_cubic(),
        "table_case": table_case(),
        "state_names": STATE_NAMES, "factor_names": FACTOR_NAMES,
        "system4_state_names": SYSTEM4_NAMES, "system4_factor_names": SYSTEM4_FACTORS,
    }


def with_cubic_parts(config, selections, time_coefficients):
    values = {f'X{i}': value for i, value in enumerate(config['initial'], 1)}
    values.update({f'F{i}': float(source) for i, source in enumerate(config['factors'], 1)})
    for kind, arguments in selections.items():
        for index, selection in enumerate(arguments):
            if selection is not None:
                argument, power = selection
                config[kind][index] = cubic_part(config[kind][index], argument, power, values)
    config['factors'] = [
        polynomial('t', *coefficients, values[f'F{i}'])
        for i, coefficients in enumerate(time_coefficients, 1)
    ]
    return config


def startup():
    """Cubic sensitivity experiment at the tabular model's initial point."""
    config = deepcopy(BASE)
    config['name'] = 'Кубические зависимости'
    config['scales'][0] = .14
    return with_cubic_parts(config, CUBIC_ARGUMENTS, [
        (2.2, 0, -1), (.15, -.45, 0), (1.4, 0, 0), (-.15, .25, 0),
        (0, 0, 0), (.1, -.45, 0), (-.15, .45, 0),
    ])


def system4_cubic(amplitude=1, offsets=None):
    config = deepcopy(BASE)
    config.update(
        name='Система (4) · кубический пример',
        additive_cubics=True,
        initial=[.25, .55, .90, .80, .03, .65, .12, .08, .65, .15, .45, .15, .15],
        scales=SYSTEM4_RADAR_LIMITS.copy(),
        radar_limits=SYSTEM4_RADAR_LIMITS.copy(),
    )
    # Copy the classroom coefficients from the previous common-coefficient cubics.
    # Every argument now has its own slot, even when the initial values coincide.
    cubics = {
        'plus': [
            (2.92, -7.92, 8.97, -2.36), (2.75, -1.11, -5.73, 12.31),
            (-1.39, 3.62, -3.31, 3.19), (19.09, -40.12, 29.81, -6.57),
            (-.79, 1.71, -1.21, .56), (-3.16, 8.10, -6.93, 3.46),
            (5.73, -9.91, 2.24, 1), (7.60, -10.61, 1.94, 1.52),
            (7.15, -9.80, 6.18, -2.25), (38.54, -60.35, 31.04, -10.68),
            (.04, -3.21, 18, -19.62), (33.29, -70.59, 56.09, -41.47),
            (-.44, .77, -.17, -.06),
        ],
        'minus': [
            (-.03, .05, -.01, -.02), (-.34, .09, 0, 0), None,
            (.01, -.02, .01, 0), None, (-.22, .61, -.48, .48),
            None, None, (.01, .03, -.02, 0), None, None, (.01, 0, .01, -.01), None,
        ],
    }
    offsets = offsets or [0] * len(config['initial'])
    config['initial'] = [round(amplitude * x + offset, 6)
                         for x, offset in zip(config['initial'], offsets, strict=True)]
    for column, (kind, rows) in enumerate(cubics.items()):
        expressions = []
        for pair, coefficients in zip(SYSTEM4_ARGUMENTS, rows, strict=True):
            arguments = pair[column].split()
            if not arguments:
                expressions.append('0')
            else:
                a, b, c, d = coefficients
                degree3, degree2, degree1 = [], [], []
                constant = d
                # Substitute X = (new_X - offset) / amplitude into each input.
                # Then multiply the derivative by amplitude. Factors keep their units.
                for argument in arguments:
                    state = argument.startswith('X')
                    scale = amplitude if state else 1
                    shift = -offsets[int(argument[1:]) - 1] / scale if state else 0
                    degree3.append(amplitude * a / scale**3)
                    degree2.append(amplitude * (3*a*shift + b) / scale**2)
                    degree1.append(amplitude * (3*a*shift**2 + 2*b*shift + c) / scale)
                    constant += ((a*shift + b)*shift + c)*shift
                values = degree3 + degree2 + degree1 + [amplitude * constant]
                expressions.append(additive_cubic_source(arguments, rounded_coefficients(values)))
        config[kind] = expressions
    config['factors'] = [
        polynomial('t', *values) for values in [
            (.60, .05, .05, .40), (.50, .10, .15, .30),
            (.20, .20, .40, .35), (.10, -.40, 0, 1.10),
            (.40, -.20, .10, .50), (.35, .15, .15, .35),
            (-.25, .80, -.60, .70), (.40, -.15, .30, .30),
        ]
    ]
    return config


PROFILE_AMPLITUDE = .25
PROFILE_OFFSETS = [.38, .48, .32, .44, .10, .32, .23, .31, .37, .40, .19, .35, .16]


def system4_profile(shifts):
    offsets = [offset + shift for offset, shift in zip(PROFILE_OFFSETS, shifts, strict=True)]
    return system4_cubic(PROFILE_AMPLITUDE, offsets)
