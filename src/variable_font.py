from __future__ import annotations

import math
from fontTools.ttLib import TTFont


def get_variable_axes(font: TTFont) -> list[dict]:
    if "fvar" not in font:
        return []
    axes = []
    seen = set()
    for axis in font["fvar"].axes:
        tag = str(axis.axisTag)
        values = tuple(float(v) for v in (axis.minValue, axis.defaultValue, axis.maxValue))
        if len(tag) != 4 or not tag.isascii() or not tag.isprintable() or tag in seen:
            raise ValueError(f"Invalid or duplicate variable axis tag: {tag!r}")
        if not all(math.isfinite(v) for v in values) or not values[0] <= values[1] <= values[2]:
            raise ValueError(f"Invalid variable axis range for {tag}: {values}")
        seen.add(tag)
        axes.append({"tag": tag, "min": values[0], "default": values[1], "max": values[2]})
    if not axes:
        raise ValueError("Font contains fvar but defines no axes")
    return axes


def get_axis_coordinates(axes: list[dict], mode: str = "default") -> dict[str, float]:
    key = {"min": "min", "default": "default", "max": "max"}[mode]
    return {axis["tag"]: float(axis[key]) for axis in axes}


def verify_axes(expected: list[dict], actual: list[dict], filename: str) -> None:
    if len(expected) != len(actual):
        raise ValueError(f"Variable axis count changed in {filename}")
    for left, right in zip(expected, actual):
        if left["tag"] != right["tag"]:
            raise ValueError(f"Variable axis tag/order changed in {filename}")
        for key in ("min", "default", "max"):
            if not math.isclose(left[key], right[key], rel_tol=0, abs_tol=1e-6):
                raise ValueError(f"Variable axis {left['tag']} {key} changed in {filename}")
