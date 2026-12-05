"""Bounded dimensional arithmetic for sourced engineering quantities.

This checks dimensions and conversions; it does not select design equations,
code editions, safety factors, or the correctness of input measurements.
"""
from __future__ import annotations

import ast
import math


class UnitError(ValueError):
    pass


# SI dimensions: length, mass, time, electric current.
ZERO = (0.0, 0.0, 0.0, 0.0)
UNITS = {
    "m": (1, (1, 0, 0, 0)), "mm": (.001, (1, 0, 0, 0)),
    "cm": (.01, (1, 0, 0, 0)), "km": (1000, (1, 0, 0, 0)),
    "ft": (.3048, (1, 0, 0, 0)), "inch": (.0254, (1, 0, 0, 0)),
    "s": (1, (0, 0, 1, 0)), "min": (60, (0, 0, 1, 0)),
    "h": (3600, (0, 0, 1, 0)),
    "kg": (1, (0, 1, 0, 0)), "g": (.001, (0, 1, 0, 0)),
    "A": (1, (0, 0, 0, 1)), "mA": (.001, (0, 0, 0, 1)),
    "N": (1, (1, 1, -2, 0)), "kN": (1000, (1, 1, -2, 0)),
    "lbf": (4.4482216152605, (1, 1, -2, 0)),
    "Pa": (1, (-1, 1, -2, 0)), "kPa": (1000, (-1, 1, -2, 0)),
    "MPa": (1e6, (-1, 1, -2, 0)),
    "psi": (6894.757293168, (-1, 1, -2, 0)),
    "J": (1, (2, 1, -2, 0)), "kJ": (1000, (2, 1, -2, 0)),
    "W": (1, (2, 1, -3, 0)), "kW": (1000, (2, 1, -3, 0)),
    "V": (1, (2, 1, -3, -1)), "ohm": (1, (2, 1, -3, -2)),
    "L": (.001, (3, 0, 0, 0)),
    "USgal": (.003785411784, (3, 0, 0, 0)),
}


def _combine(left, right, op):
    a, da = left
    b, db = right
    if op in (ast.Add, ast.Sub):
        if da != db:
            raise UnitError("cannot add or subtract unlike dimensions")
        return ((a + b if op is ast.Add else a - b), da)
    if op is ast.Mult:
        return a * b, tuple(x + y for x, y in zip(da, db))
    if op is ast.Div:
        if not b:
            raise UnitError("division by zero")
        return a / b, tuple(x - y for x, y in zip(da, db))
    raise UnitError("operator is not permitted")


def _evaluate(node, names, depth=0):
    if depth > 20:
        raise UnitError("expression is too deep")
    if isinstance(node, ast.Constant) and type(node.value) in (int, float):
        return float(node.value), ZERO
    if isinstance(node, ast.Name) and node.id in names:
        return names[node.id]
    if isinstance(node, ast.UnaryOp) and type(node.op) in (ast.UAdd, ast.USub):
        value, dims = _evaluate(node.operand, names, depth + 1)
        return (-value if isinstance(node.op, ast.USub) else value), dims
    if isinstance(node, ast.BinOp):
        left = _evaluate(node.left, names, depth + 1)
        right = _evaluate(node.right, names, depth + 1)
        if isinstance(node.op, ast.Pow):
            power, dims = right
            if dims != ZERO or power not in (-4, -3, -2, -1, -.5, 0, .5, 1, 2, 3, 4):
                raise UnitError("power must be a bounded dimensionless exponent")
            try:
                return left[0] ** power, tuple(x * power for x in left[1])
            except (ValueError, ZeroDivisionError, OverflowError):
                raise UnitError("power is undefined for this value") from None
        return _combine(left, right, type(node.op))
    raise UnitError("unsupported expression syntax")


def _expression(expression, names):
    if not isinstance(expression, str) or not expression or len(expression) > 500:
        raise UnitError("expression must contain 1 to 500 characters")
    try:
        tree = ast.parse(expression.replace("^", "**"), mode="eval")
    except SyntaxError:
        raise UnitError("invalid expression") from None
    value, dims = _evaluate(tree.body, names)
    if isinstance(value, complex) or not math.isfinite(value):
        raise UnitError("result must be finite and real")
    return value, dims


def calculate(expression, quantities, output_unit="1"):
    """Evaluate an expression with explicit sourced values and a target unit.

    Example: calculate('force / area', {'force': {'value': 10,
    'unit': 'kN', 'source': 'loads.csv row 4'}, 'area': {'value': 2,
    'unit': 'm^2', 'source': 'plan sheet S2'}}, 'kPa').
    """
    if not isinstance(quantities, dict) or len(quantities) > 32:
        raise UnitError("quantities must be an object with at most 32 entries")
    names, sources = {}, {}
    for name, entry in quantities.items():
        if (not isinstance(name, str) or not name.isidentifier() or
                name.startswith("__") or name in UNITS or not isinstance(entry, dict)):
            raise UnitError("invalid quantity name or record")
        value, unit = entry.get("value"), entry.get("unit")
        if type(value) not in (int, float) or not math.isfinite(value):
            raise UnitError("quantity value must be finite")
        if not isinstance(unit, str):
            raise UnitError("quantity requires an explicit unit")
        factor, dims = _expression(unit, UNITS)
        if factor <= 0:
            raise UnitError("unit scale must be positive")
        names[name] = value * factor, dims
        if isinstance(entry.get("source"), str):
            sources[name] = entry["source"][:300]
    si_value, dims = _expression(expression, names)
    if not isinstance(output_unit, str):
        raise UnitError("output unit must be text")
    factor, target_dims = _expression(output_unit, UNITS)
    if dims != target_dims or factor <= 0:
        raise UnitError("output unit has incompatible dimensions")
    result = si_value / factor
    if not math.isfinite(result):
        raise UnitError("converted result must be finite")
    return {"value": result, "unit": output_unit, "si_value": si_value,
            "dimensions_L_M_T_I": dims, "sources": sources,
            "scope": "Dimensional arithmetic only; inputs and design equation remain unverified."}
