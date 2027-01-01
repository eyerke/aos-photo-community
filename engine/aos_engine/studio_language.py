"""Read a whole photographic adjustment or ask for clarification. Never guess units."""

import re
from fractions import Fraction

_FIELDS = {
    "exposure": "Exposure2012",
    "exp": "Exposure2012",
    "ev": "Exposure2012",
    "temperature": "Temperature",
    "temp": "Temperature",
    "wb": "Temperature",
    "white balance": "Temperature",
    "tint": "Tint",
    "contrast": "Contrast2012",
    "highlights": "Highlights2012",
    "shadows": "Shadows2012",
    "vibrance": "Vibrance",
    "texture": "Texture",
    "clarity": "Clarity2012",
    "saturation": "Saturation",
    "sat": "Saturation",
}
_NAMED = "|".join(_FIELDS)
_AMOUNT = r"([+-]?\s*(?:\d+/\d+|\d*\.\d+|\d+))"
_UNIT = r"(ev|stops?|k|kelvin)?"
_STOPS = {"⅓": "1/3", "⅔": "2/3", "½": "1/2", "¼": "1/4", "¾": "3/4"}
_RELATIVE = {
    "raise": 1,
    "push": 1,
    "lift": 1,
    "increase": 1,
    "add": 1,
    "boost": 1,
    "open up": 1,
    "open": 1,
    "bring up": 1,
    "pull": -1,
    "bring down": -1,
    "lower": -1,
    "drop": -1,
    "cut": -1,
    "reduce": -1,
    "back off": -1,
    "bring back": -1,
    "recover": -1,
}
_VERBS = "|".join(_RELATIVE)
_DEFAULTS = {
    "Highlights2012": 18,
    "Shadows2012": 16,
    "Texture": 6,
    "Clarity2012": 6,
    "Vibrance": 8,
    "Contrast2012": 8,
    "Saturation": 6,
    "Exposure2012": 0.2,
}
_CLARIFY = {
    "intent": "help",
    "answer": "Use relative changes, for example “Exposure +⅓ EV, highlights −15, temp +200 K”. I’ll preview the full request together. Nothing changed.",
}


def _amount(value, unit, field, direction):
    text = value.replace(" ", "")
    if field == "Exposure2012":
        if unit not in (None, "ev", "stop", "stops"):
            raise ValueError
    elif field == "Temperature":
        if unit not in (None, "k", "kelvin"):
            raise ValueError
    elif unit:
        raise ValueError
    number = Fraction(text.lstrip("+"))
    if field != "Exposure2012" and number.denominator != 1:
        raise ValueError
    if direction:
        if text.startswith(("+", "-")) and (number > 0) != (direction > 0):
            raise ValueError
        number = abs(number) * direction
    elif not text.startswith(("+", "-")):
        # e.g. WB 5000 K is an absolute setting, never a delta.
        raise ValueError
    return round(float(number), 2) if field == "Exposure2012" else int(number)


def _part(part):
    named = re.fullmatch(
        rf"(?:({_VERBS}) )?(?:the )?({_NAMED})\s*(?:by\s*)?{_AMOUNT}\s*{_UNIT}", part
    )
    if named:
        verb, label, amount, unit = named.groups()
        field = _FIELDS[label]
        return field, _amount(amount, unit, field, _RELATIVE.get(verb))
    words = re.fullmatch(rf"({_VERBS}) (?:the )?({_NAMED})", part)
    if words:
        field = _FIELDS[words[2]]
        return field, _DEFAULTS[field] * _RELATIVE[words[1]]
    warm = re.fullmatch(
        rf"(warm|cool)(?: it| this| this photo)?(?: up| down)?(?: by)?\s+{_AMOUNT}\s*(k|kelvin)",
        part,
    )
    if warm:
        return "Temperature", _amount(
            warm[2], warm[3], "Temperature", 1 if warm[1] == "warm" else -1
        )
    offset = re.fullmatch(
        rf"(?:(push|pull|lift|drop|open up|back off|brighten|darken)(?: this photo| this| it| exposure)?(?: by)? )?{_AMOUNT}\s*(ev|stops?)",
        part,
    )
    if offset:
        direction = {"darken": -1, "brighten": 1}.get(
            offset[1], _RELATIVE.get(offset[1])
        )
        return "Exposure2012", _amount(offset[2], offset[3], "Exposure2012", direction)
    return None


def recipe(q):
    from .studio_edits import LIMITS

    text = re.sub(
        r"^(?:(?:please|can you|could you|now|also|and|then)\s+)+", "", q.rstrip(".!?")
    )
    text = text.replace("−", "-").replace("–", "-")
    for symbol, digits in _STOPS.items():
        text = text.replace(symbol, digits)
    text = re.sub(r"\b(?:a |one )?third (?:of )?(?:a )?stop\b", "1/3 stop", text)
    text = re.sub(r"\btwo[ -]thirds (?:of )?(?:a )?stop\b", "2/3 stop", text)
    text = re.sub(r"\bhalf (?:of )?(?:a )?stop\b", "1/2 stop", text)
    text = re.sub(r"\b(1/2|1/3|2/3) (?:of )?a stop\b", r"\1 stop", text)
    text = re.sub(r"^on (?:just )?this (?:one|frame|photo),?\s+", "", text)
    text = re.sub(
        r"\s+(?:on |for )?(?:just |only )?this (?:one|frame|photo)(?: only)?$", "", text
    )
    text = re.sub(
        r"^(brighten|darken|lift|drop|push|pull) (?:the |my )?(entire shoot|whole shoot|story|scene|flagged photos) by (.+)$",
        r"\1 by \3 on \2",
        text,
    )
    scope = "frame"
    target = re.search(
        r"\s+(?:on|across|for) (?:the |my |this )?(story|scene|flagged photos|five[ -]star photos|entire shoot|whole shoot)$",
        text,
    )
    if target:
        scope = {
            "story": "story",
            "scene": "scene",
            "flagged photos": "shortlist",
            "entire shoot": "shoot",
            "whole shoot": "shoot",
        }.get(target[1], "stars")
        text = text[: target.start()]
    if re.fullmatch(
        r"(?:the |her )?(?:wedding )?dress (?:is |looks )?(?:too bright|blown out|too white)",
        text,
    ):
        return {
            "intent": "help",
            "answer": "I can soften bright areas across the whole photo. I can’t isolate just the dress here. Say “pull the highlights” to compare. Fully clipped detail may be lost.",
        }
    if re.fullmatch(
        r"(?:dodge|lift) (?:the )?(?:subjects?|couple|faces?|people)", text
    ):
        return {
            "intent": "adjust",
            "scope": scope,
            "control": "subject",
            "delta": 0.45,
            "answer": "Lighten the people. Check the edges of the estimated mask.",
        }
    if text in ("burn the background", "burn in the background", "burn background"):
        return {
            "intent": "adjust",
            "scope": scope,
            "control": "background",
            "delta": 0.45,
            "answer": "Darken the background. Check the edges around the people.",
        }
    parts = re.split(r"\s*[,;]\s*(?:and )?|\s+and\s+", text)
    technical = bool(
        re.search(
            rf"(?:\d\s*(?:ev|kelvin|k|stops?)\b|\b(?:{_NAMED})\s*(?:by\s*)?[+-]?\s*\d)",
            text,
        )
    )
    if re.search(r"\b(?:dress|ring|veil|suit)\b", text) and re.search(
        r"\b(?:just|only|brighter|highlights?|darker|brighten|darken|too bright|blown out)\b",
        text,
    ):
        return {
            "intent": "help",
            "answer": "I can’t isolate that item reliably. Try “pull the highlights” to compare a change to bright areas across the whole photo.",
        }
    if not technical and not re.match(rf"(?:{_VERBS}) (?:the )?(?:{_NAMED})\b", text):
        return None
    if re.match(r"(?:what|how|show|why|find|compare|which)\b", text):
        return None
    changes = {}
    try:
        for part in parts:
            parsed = _part(part)
            if not parsed:
                return _CLARIFY if technical or changes else None
            field, value = parsed
            if field in changes or not value or abs(value) > LIMITS[field]:
                return {
                    "intent": "help",
                    "answer": f"Use one nonzero change per control. Keep {field.removesuffix('2012').lower()} within ±{LIMITS[field]} per adjustment. Nothing changed.",
                }
            changes[field] = value
    except (ValueError, KeyError, ZeroDivisionError, OverflowError):
        return _CLARIFY
    if len(changes) == 1:
        key, value = next(iter(changes.items()))
        return {"intent": "adjust", "control": key, "delta": value, "scope": scope}
    return {"intent": "adjust", "changes": changes, "scope": scope}


def selection_changes(text):
    """Interpret a whole, local adjustment without inferring any new targets."""

    from .studio_edits import LIMITS
    from .studio_planner import everyday

    error = "Describe the change for just these photos. Try “a little brighter and warmer” or “Exposure +⅓ EV, highlights −15”."
    if not isinstance(text, str) or not 1 <= len(text) <= 240:
        raise ValueError(error)
    q = " ".join(text.lower().split()).rstrip(".!?")
    q = re.sub(r"^(?:(?:please|can you|could you) )+", "", q)
    q = re.sub(r"^make (?:these(?: photos| shots)?|them) ", "", q)
    q = re.sub(
        r"^(brighten|darken|warm|cool) (?:these(?: photos| shots)?|them)\b", r"\1", q
    )
    q = re.sub(r" (?:on|for) (?:these(?: photos| shots)?|them)$", "", q)
    # recipe() also accepts single-frame and shoot-wide requests. Never
    # reinterpret a scope, exception or mixed instruction as a selection.
    if re.search(
        r"\b(?:it|this|that|one photo|frame|photos?|them|only|just|except|without|all|whole|every|shoot|gallery|story|scene)\b",
        q,
    ):
        raise ValueError(error)
    changes = {}
    for part in re.split(r"\s*[,;]\s*(?:and )?|\s+and\s+", q):
        part = {
            "brighten": "brighter",
            "darken": "darker",
            "warm up": "warmer",
            "cool down": "cooler",
        }.get(part, part)
        if re.fullmatch(
            r"(?:(?:a little|a bit|a touch|a tad|slightly) )?"
            r"(?:brighter|lighter|darker|warmer|cooler|softer|dreamier|punchier|richer|more punch|more light|"
            r"more colou?r|less colorful|tone down the colou?rs|less yellow|less orange|less blue|"
            r"less green|less pink|softer light|shadow detail|more sunshine|golden glow)",
            part,
        ):
            parsed = everyday(part)
        else:
            parsed = recipe(part)
        if (
            not parsed
            or parsed.get("intent") != "adjust"
            or parsed.get("scope") != "frame"
        ):
            raise ValueError(error)
        key = parsed.get("control")
        value = parsed.get("delta")
        if key not in LIMITS or key in changes or not value or abs(value) > LIMITS[key]:
            raise ValueError(error)
        changes[key] = value
    return changes
