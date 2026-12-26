"""Parse Lightroom's Lua-like develop blob.

Only assignments at the top level of `s = { ... }` are kept. Nested tables
such as Look.Parameters are skipped so a look's defaults cannot replace the
slider the photographer actually set.
"""

from __future__ import annotations

from aos_engine.train import KEY_SLIDERS


def parse_develop_text(text: str | None, *, populated_tables: set[str] | None = None,
                       capture_tables: frozenset[str] = frozenset(),
                       check_fields: frozenset[str] = frozenset()) -> dict:
    if not text:
        return {}
    start = text.find("{")
    if start < 0:
        return {}
    i = start + 1
    depth = 1
    n = len(text)
    out: dict = {}
    while i < n and depth >= 1:
        while i < n and text[i] in " \t\r\n,":
            i += 1
        if i >= n:
            break
        if text[i] == "}":
            depth -= 1
            i += 1
            if depth == 0:
                break
            continue
        if depth != 1:
            i += 1
            continue
        key_at = i
        key, i = _read_key(text, i)
        if i == key_at:
            i += 1
            continue
        while i < n and text[i] in " \t":
            i += 1
        if i < n and text[i] == "=":
            i += 1
        while i < n and text[i] in " \t\r\n":
            i += 1
        if i >= n:
            break
        if key in capture_tables and (key in out or text[i] != "{"):
            raise ValueError("Ambiguous develop table")
        if key in check_fields and (key in out or text[i] == "{"):
            raise ValueError("Ambiguous develop field")
        if text[i] == "{":
            start = i
            i = _skip_table(text, i)
            if key in capture_tables:
                if i-start > 8192 or text[i-1] != "}":
                    raise ValueError("Unsupported develop table")
                out[key] = text[start+1:i-1]
            # For everything else collect names only. Never expose local adjustment payloads or
            # treat their slider values as global develop settings.
            if populated_tables is not None and (text[i-1] != "}" or text[start+1:i-1].strip()):
                populated_tables.add(key)
            continue
        value, i = _read_scalar(text, i)
        if key in check_fields and (value is _MISSING or (i < n and text[i] not in ",} \r\n\t")):
            raise ValueError("Malformed develop field")
        if key and value is not _MISSING:
            out[key] = value
    if check_fields and depth:
        raise ValueError("Incomplete develop record")
    return out


_MISSING = object()


def slider_values(parsed: dict) -> dict[str, float] | None:
    """The ten key sliders. Temperature/Tint fall back to the Custom* keys."""
    if not parsed:
        return None
    values: dict[str, float] = {}
    for name in KEY_SLIDERS:
        raw = parsed.get(name)
        if name == "Temperature" and not isinstance(raw, (int, float)):
            raw = parsed.get("CustomTemperature")
        if name == "Tint" and not isinstance(raw, (int, float)):
            raw = parsed.get("CustomTint")
        if isinstance(raw, (int, float)) and not isinstance(raw, bool):
            values[name] = float(raw)
    if "Exposure2012" not in values and "Temperature" not in values:
        return None
    defaults = {
        "Exposure2012": 0.0,
        "Temperature": 5500.0,
        "Tint": 0.0,
        "Contrast2012": 0.0,
        "Highlights2012": 0.0,
        "Shadows2012": 0.0,
        "Whites2012": 0.0,
        "Blacks2012": 0.0,
        "Vibrance": 0.0,
        "Saturation": 0.0,
    }
    filled = 0
    for name, default in defaults.items():
        if name not in values:
            values[name] = default
            filled += 1
    values["_filled"] = float(filled)
    return values


def _read_key(text: str, i: int) -> tuple[str, int]:
    n = len(text)
    if i < n and text[i] == "[":
        i += 1
        if i < n and text[i] == '"':
            value, i = _read_string(text, i)
            while i < n and text[i] != "]":
                i += 1
            return str(value), min(n, i + 1)
    start = i
    while i < n and (text[i].isalnum() or text[i] == "_"):
        i += 1
    return text[start:i], i


def _read_scalar(text: str, i: int) -> tuple[object, int]:
    n = len(text)
    if i >= n:
        return _MISSING, i
    if text[i] == '"':
        return _read_string(text, i)
    if text.startswith("true", i):
        return True, i + 4
    if text.startswith("false", i):
        return False, i + 5
    start = i
    if text[i] in "+-":
        i += 1
    saw_digit = False
    while i < n and (text[i].isdigit() or text[i] in ".eE+-"):
        if text[i] in "+-" and i > start and text[i - 1] not in "eE":
            break
        if text[i].isdigit():
            saw_digit = True
        i += 1
    token = text[start:i]
    if not saw_digit:
        return _MISSING, i
    try:
        if any(ch in token for ch in ".eE"):
            return float(token), i
        return int(token), i
    except ValueError:
        return _MISSING, i


def _read_string(text: str, i: int) -> tuple[str, int]:
    i += 1
    chars: list[str] = []
    n = len(text)
    while i < n:
        if text[i] == "\\":
            if i + 1 < n:
                chars.append(text[i + 1])
                i += 2
                continue
        if text[i] == '"':
            return "".join(chars), i + 1
        chars.append(text[i])
        i += 1
    return "".join(chars), i


def _skip_table(text: str, i: int) -> int:
    depth = 0
    n = len(text)
    in_string = False
    while i < n:
        ch = text[i]
        if in_string:
            if ch == "\\":
                i += 2
                continue
            if ch == '"':
                in_string = False
            i += 1
            continue
        if ch == '"':
            in_string = True
            i += 1
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return i + 1
        i += 1
    return i
