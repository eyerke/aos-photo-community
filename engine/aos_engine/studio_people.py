"""Direct, local face-light review. Never translate a set into a single slider."""

import re

from . import studio_story

_SCOPES = {
    "group": r"(?:these|those|them|these ones|those ones|(?:these|those|selected|the selected|my selected) (?:photos|images|frames|shots)|(?:(?:my|the|this|our|current) )?(?:current )?(?:selection|group|results))",
    "shortlist": r"(?:(?:my|the|our) )?(?:shortlist|flagged photos|shortlisted photos)",
    "stars": r"(?:(?:my|the|our) )?(?:five|5)[ -]star (?:photos|images|shots)",
    "edited": r"(?:(?:all|my|the|our) )?(?:edits|edited photos|edited images)",
    "shoot": r"(?:all (?:photos|images|shots)|(?:(?:this|my|our|the) )?(?:whole |entire )?(?:shoot|gallery|set))",
}
_HELP = {
    "intent": "help",
    "answer": "I can lift one shadowed face per photo. Try “Brighten only faces in my shortlist” or select photos and ask “Lift just the faces in these.”",
}


def command(text):
    q = " ".join(text.casefold().replace("’", "'").split()).rstrip(".?!")
    q = re.sub(r"^(?:(?:please|can you|could you|hey) )+", "", q)
    if dim := _dim_faces(q):
        return dim
    # The generic planner and external tools have no authority to move a prior brush.
    if re.search(
        r"\b(?:face brushes|face brush|face light|light on (?:the |his |her |their )?faces?|faces? (?:light|brightness))\b",
        q,
    ) and re.search(
        r"\b(?:softer|soften|gentler|less|reduce|weaker|half|lower|dial back|tone down|ease off|back off|too much)\b",
        q,
    ):
        return {
            "intent": "help",
            "answer": "Use Less light on the last face edit in Studio to preview a gentler brush.",
        }
    if not re.search(r"\b(?:people|faces)\b", q) or not re.match(
        r"^(?:(?:only|just) )?(?:brighten|lighten|lift|fix|recover|dodge|bring up|add light to|make)\b",
        q,
    ):
        return
    if re.search(r"\bmake\b", q):
        rewrite = re.fullmatch(
            r"((?:(?:just|only) )?)make (.+?) (?:a little |a bit )?(?:brighter|lighter|less dark)(.*)",
            q,
        )
        if not rewrite:
            return
        q = f"{rewrite[1]}brighten {rewrite[2]}{rewrite[3]}"
    # Preserve the existing whole-photo lighting check and single subject tools.
    local = re.search(
        r"\b(?:only|just|both|every|each|all (?:the )?faces|dodge|face brush|these|those|group|selection|selected|results)\b",
        q,
    )
    if not local and not (
        (
            "faces" in q
            and re.search(
                r"\b(?:background|sky|rest of|shortlist|shoot|gallery|set|photos|images|frames|shots)\b",
                q,
            )
        )
        or (
            "people" in q
            and re.search(
                r"\b(?:shadow\w*|shade|backlit|dark|shortlist|shoot|gallery|set|photos|images|frames|shots)\b",
                q,
            )
        )
    ):
        return
    if not local and re.fullmatch(
        r"(?:fix|brighten|lift|recover|bring up) (?:the |any )?(?:(?:dark|shadowed|backlit|underexposed|bright|blown out|clipped|overexposed) faces|faces (?:in (?:the )?(?:shadows?|shade)|(?:that (?:look|are) )?too (?:dark|bright))) (?:in|across|on|from) (?:(?:the|our|my|this|all) )?(?:edited photos|edits|photos|shortlist|(?:whole |entire )?(?:shoot|set|gallery)|(?:five|5)[ -]star photos)",
        q,
    ):
        return
    q = re.sub(
        r",? (?:and |but )?(?:without (?:changing|touching|brightening)|leave|keep|don't (?:change|touch|brighten)) (?:the )?(?:backgrounds?|sky|rest of (?:the )?(?:photo|image|scene))(?: alone| unchanged| as is| the same)?$",
        "",
        q,
    )
    match = re.fullmatch(
        r"(?:(?:just|only) )?(?:brighten|lighten|lift|fix|recover|dodge|bring up|add light to) "
        r"(?:(?:just|only) )?(?:the |any )?(?:(?:dark|shadowed|backlit|underexposed) )?(?:faces|people)"
        r"(?: in (?:the )?(?:shade|shadows?)| (?:that (?:look|are) )?too dark)?(?: only)?"
        r"(?: (?:in|on|across|from|for) (.+))?",
        q,
    )
    if not match:
        return dict(_HELP)
    target = match[1]
    if not target:
        return {"intent": "faceBrushSet", "scope": "context"}
    for key, pattern in _SCOPES.items():
        if re.fullmatch(pattern, target):
            return {"intent": "faceBrushSet", "scope": key}
    return dict(_HELP)


def _dim_faces(q):
    """Keep a local request out of the global exposure and slider parsers."""
    if not re.search(r"\bfaces\b", q) or not re.match(
        r"^(?:(?:just|only) )?(?:tone down|dim|darken|bring down|pull back|burn|reduce (?:the )?(?:brightness|light) on|soften (?:the )?highlights on|make .*?(?:less bright|darker)|(?:the |these |those )?faces (?:are|look) (?:a little |a bit |slightly )?too bright)\b",
        q,
    ):
        return
    if re.search(
        r"\b(?:texture|skin smoothing|noise|focus|sharpness|clarity|redness|wrinkles)\b",
        q,
    ):
        return
    q = re.sub(
        r",? (?:and |but )?(?:without (?:changing|touching|darkening)|leave|keep|preserve|don't (?:change|touch|darken)) (?:the )?(?:backgrounds?|sky|warmth|color|rest of (?:the )?(?:photo|image|scene))(?: alone| unchanged| as is| the same)?$",
        "",
        q,
    )
    match = re.fullmatch(
        r"(?:(?:just|only) )?(?:(?:tone down(?: (?:the )?highlights on)?|dim|darken|bring down|pull back|burn|reduce (?:the )?(?:light|brightness) on|soften (?:the )?highlights on|make) )?"
        r"(?:(?:just|only) )?(?:the |any |these |those )?(?:(?:too |overly )?(?:bright|blown out|clipped|overexposed) )?faces"
        r"(?: (?:that )?(?:are|look) (?:a little |a bit |slightly )?too bright)?(?: only)?(?: a little| a bit| slightly)?(?: less bright| darker)?"
        r"(?: (?:in|on|across|from|for) (.+))?",
        q,
    )
    if match:
        target = match[1]
        if not target:
            scope = "group" if re.search(r"\b(?:these|those) faces\b", q) else "context"
        else:
            scope = next(
                (k for k, v in _SCOPES.items() if re.fullmatch(v, target)), None
            )
        if scope:
            return {"intent": "faceBrushSet", "scope": scope, "care": "faceDim"}
    return {
        "intent": "help",
        "answer": "Try “Tone down bright faces in these photos” or attach one photo and ask “Make her face a little less bright.”",
    }


BRUSH_MODES = {"face": "shade", "faceDim": "bright"}


def validate(body):
    """Brush permissions are deliberately narrower than general lighting scans."""
    scope = body["scope"]
    fields = {"action", "scope", "faces", "care"}
    if scope == "photo":
        fields.add("frame")
    elif scope == "group":
        fields.add("group")
        if body.get("sourceScope") in ("shortlist", "stars"):
            fields.add("sourceScope")
    elif scope not in ("edited", "shoot", "stars", "shortlist"):
        raise ValueError("Choose editable photos for face light.")
    if (
        set(body) != fields
        or not isinstance(body["care"], str)
        or body["care"] not in BRUSH_MODES
        or body["faces"] != BRUSH_MODES[body["care"]]
    ):
        raise ValueError("Choose one photo or one set for face light.")


def verify(engine, sid, report):
    if "sourceScope" in report:
        studio_story.verify_group(
            engine, sid, report["members"], report["sourceScope"], None
        )
