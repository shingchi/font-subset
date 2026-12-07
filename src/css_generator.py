from __future__ import annotations


def _fmt(value: float) -> str:
    if float(value).is_integer():
        return str(int(value))
    return format(float(value), ".6g")


def _quote(value: str) -> str:
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def generate_css(family: str, style: str, weight: int,
                 subsets: list[dict], axes: list[dict]) -> tuple[str, str]:
    by_file: dict[str, list[str]] = {}
    for item in subsets:
        by_file.setdefault(item["filename"], []).append(item["unicode_range"])
    lines: list[str] = []
    for filename, ranges in sorted(by_file.items()):
        unicode_range = ",\n    ".join(ranges)
        weight_axis = next((axis for axis in axes if axis["tag"] == "wght"), None)
        stretch_axis = next((axis for axis in axes if axis["tag"] == "wdth"), None)
        face_weight = f"{_fmt(max(1, min(1000, weight_axis['min'])))} {_fmt(max(1, min(1000, weight_axis['max'])))}" if weight_axis else str(weight)
        style_axis = next((axis for axis in axes if axis["tag"] == "ital"), None)
        slant_axis = next((axis for axis in axes if axis["tag"] == "slnt"), None)
        style_descriptors: list[str] = []
        if style_axis:
            if style_axis["min"] <= 0 <= style_axis["max"] and style_axis["max"] > 0:
                style_descriptors.append("normal italic")
            elif style_axis["min"] > 0:
                style_descriptors.append("italic")
        if slant_axis:
            # OpenType slnt uses the opposite sign to CSS oblique angles.
            low_angle = max(-90.0, min(90.0, -slant_axis["max"]))
            high_angle = max(-90.0, min(90.0, -slant_axis["min"]))
            style_descriptors.append(f"oblique {_fmt(low_angle)}deg {_fmt(high_angle)}deg")
        if not style_descriptors:
            style_descriptors.append(style)
        for face_style in style_descriptors:
            declarations = [
                f"  font-family: {_quote(family)};",
                f"  src: url({_quote(filename)}) format(\"woff2\");",
                f"  font-style: {face_style};",
                f"  font-weight: {face_weight};",
            ]
            if stretch_axis and stretch_axis["min"] > 0:
                low = stretch_axis["min"]
                high = max(low, stretch_axis["max"])
                declarations.append(f"  font-stretch: {_fmt(low)}% {_fmt(high)}%;")
            declarations.extend(["  font-display: swap;", f"  unicode-range: {unicode_range};"])
            lines.append("@font-face {\n" + "\n".join(declarations) + "\n}")
    css = "\n\n".join(lines) + "\n"
    # Each declaration already ends with a delimiter, so joining trimmed lines
    # removes formatting whitespace without touching quoted family names or URLs.
    minified = "".join(line.strip() for line in css.splitlines())
    return css, minified
