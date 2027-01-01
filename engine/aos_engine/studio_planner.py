"""Propose typed actions. The model has no tools, paths, gallery context or execution capability."""

import json
import re

import httpx
from fastapi import HTTPException

from .critique import ENDPOINT, MODEL, _key

ACTIONS = {
    "inspect": "check a photo histogram, exposure or EXIF",
    "find": "search by visual subject, lighting, star rating or focal length",
    "agents": "connect or disconnect external agents via MCP",
    "workflow": "set up card import, backup and automation",
    "looks": "choose style references, portfolio or match a finished photograph",
    "story": "build a shortlist, album or wedding story",
    "coverage": "summarize a shoot, camera and lens coverage or progress",
    "adjust": "preview a relative slider adjustment (delta is signed, absolute units, exposure in EV). Use match for matching a library of finished edits",
    "finish": "export or finish in Lightroom",
    "consistency": "inspect consistency or outliers",
    "retouch": "retouch a photo",
    "import": "open the import dialog",
    "styles": "manage presets",
    "settings": "open app settings",
    "review": "review or edit the current shoot",
    "profile": "start a new portrait review",
    "help": "anything else, including destructive or unsupported requests",
}
CONTROLS = {
    "Exposure2012": (r"bright|expos|dark|lighten", 0.2),
    "Temperature": (r"warm|cool|temperature", 200),
    "Tint": (r"tint|magenta|green", 3),
    "Contrast2012": (r"punch|contrast", 6),
    "Highlights2012": (r"highlights", -10),
    "Shadows2012": (r"shadows", 10),
    "Texture": (r"texture|smoother|soften", -5),
    "Clarity2012": (r"clarity", 4),
    "Vibrance": (r"vibran", 5),
    "Saturation": (r"saturat", 4),
    "match": (r"match|my look|my style", 0),
}
SCOPES = ["frame", "scene", "story", "shortlist", "stars", "shoot"]
MODES = ["import", "cull", "story", "edit", "edit-story"]
PROPERTIES = {
    "intent": {"type": "string", "enum": list(ACTIONS)},
    "count": {"type": "integer", "minimum": 1, "maximum": 100},
    "control": {"type": "string", "enum": list(CONTROLS)},
    "delta": {"type": "number"},
    "scope": {"type": "string", "enum": SCOPES},
    "mode": {"type": "string", "enum": MODES},
    "answer": {"type": "string"},
}
SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": list(PROPERTIES),
    "properties": PROPERTIES,
}


def details(text, intent):
    control = "Exposure2012"
    delta = 0.2
    for key, (pattern, step) in CONTROLS.items():
        if re.search(pattern, text, re.IGNORECASE):
            control = key
            delta = step
            if intent in (
                "help",
                "review",
                "story",
                "looks",
                "coverage",
            ) and not re.search(
                "website|portfolio|reference images|look library|show my look",
                text,
                re.IGNORECASE,
            ):
                intent = "adjust"
            break
    scope = "frame"
    for key, pattern in [
        ("story", "story|album"),
        ("scene", "scene"),
        ("stars", "5.star|five.star"),
        ("shortlist", "shortlist|flagged"),
        (
            "shoot",
            "all (?:the |my |these )?(?:photos|pictures|images|shots)|whole (?:shoot|gallery|wedding)|entire (?:shoot|gallery|wedding)|every photo|all of them",
        ),
    ]:
        if re.search(pattern, text, re.IGNORECASE):
            scope = key
            break
    value = re.search(
        r"(?<![\w.])([+-]?(?:\d*\.)?\d+)(?![\w.]|.star)", text, re.IGNORECASE
    )
    if value and abs(float(value[1])) < 10000:
        delta = float(value[1])
    if re.search(
        "decrease|lower|less|cool|reduce|dark|softer|down|desaturate",
        text,
        re.IGNORECASE,
    ):
        delta = -abs(delta)
    elif re.search("increase|raise|more|lift|higher", text, re.IGNORECASE):
        delta = abs(delta)
    if re.search("delete|erase|format|publish|upload|remove", text, re.IGNORECASE):
        intent = "help"
    if re.search(r"\b(how many|which camera|what lens)\b", text, re.IGNORECASE):
        intent = "coverage"
    mode = "cull" if re.search("cull", text, re.IGNORECASE) else "import"
    edit = bool(re.search(r"\bedit", text, re.IGNORECASE))
    if re.search("story|album|highlight", text, re.IGNORECASE):
        mode = "edit-story" if edit else "story"
    elif edit:
        mode = "edit"
    return {
        "intent": intent,
        "scope": scope,
        "control": control,
        "delta": delta,
        "mode": mode,
    }


def everyday(text):
    """Translate ordinary descriptions into small reversible changes on the Mac."""
    from .studio_people import command as people_command
    from .studio_tone import command as tone_command

    if people := people_command(text):
        return people
    if tone := tone_command(text):
        return tone

    q = " ".join(text.lower().replace("’", "'").split())

    def has(pattern):
        return re.search(pattern, q) is not None

    if has(r"^(?:am i|are|did i|is|any|check for|do i|have i)\b") and has(
        r"\b(?:clipp(?:ed|ing)|blown|blow|crushed|losing detail|lost detail)\b"
    ):
        return {"intent": "inspect"}

    if has(
        r"\b(what (?:did (?:i|we|you)|have (?:i|we|you)) (?:export|deliver)(?:ed)?|show (?:me )?(?:my |the |this photo.s )?(?:exports|exported copies)|previous exports?)\b"
    ):
        return {"intent": "history", "mode": "exports"}
    if has(
        r"\b(lineage|(?:photo |edit |version )?history|earlier versions?|past edits?|what (?:did (?:you|we|i) change|changed|edits (?:did|have)|profile (?:did|was|is))|how (?:was this|did (?:you|we)) edit)\b"
    ):
        return {"intent": "history"}
    from aos_photo.studio_delivery import command as delivery

    chain = re.fullmatch(
        r"(.+?)\s*,?\s+(?:and then|then|and)\s+((?:export|deliver)\b.*)",
        text,
        re.IGNORECASE,
    )
    if chain and not re.search(
        r"\b(?:export|deliver|rename)\b", chain[1], re.IGNORECASE
    ):
        from .studio_profiles import command as profile_command

        request = delivery(chain[2])
        edit = (
            profile_command(chain[1].rstrip(",")) or everyday(chain[1].rstrip(","))
            if request and request["intent"] == "delivery"
            else None
        )
        scope = (edit or {}).get("scope", "frame")
        if (
            edit
            and (
                edit["intent"] == "adjust"
                or (
                    edit["intent"] == "profiles"
                    and edit.get("mode") == "use"
                    and request["scope"] == "choose"
                    and not re.search(
                        r"\b(?:shoot|story|album|entire|whole|scene|selected|only|both|but)\b",
                        re.split(
                            r"\b(?:named|called)\b",
                            chain[2],
                            maxsplit=1,
                            flags=re.IGNORECASE,
                        )[0],
                        re.IGNORECASE,
                    )
                )
            )
            and not request.get("section")
            and request["scope"] in ("choose", scope)
            and not re.search(
                r"\b(?:selected|other|rest|except|different|first|last|all|flagged|stars)\b",
                chain[2],
                re.IGNORECASE,
            )
        ):
            return dict(edit, afterExport=request["delivery"])
        return {
            "intent": "help",
            "answer": "Let’s review the edit first. Then I can export those same photos as copies.",
        }
    from .studio_language import recipe

    # Keep both halves of the request. The single-slider fallback used to
    # raise highlights when the requested change was to the shadows.
    if re.fullmatch(
        r"(?:please )?(?:lift|raise|open up|brighten|lighten) (?:the )?shadows,? "
        r"(?:(?:but|and|while) )?(?:protect(?:ing)?|preserv(?:e|ing)|save) (?:the )?highlights"
        r"(?: (?:on|in) this (?:photo|image|frame))?[.!?]?",
        q,
    ):
        return {
            "intent": "adjust",
            "scope": "frame",
            "changes": {"Shadows2012": 18, "Highlights2012": -12},
        }
    parsed = recipe(q)
    if parsed:
        return parsed
    export = delivery(text)
    if export:
        return export
    scope = details(q, "adjust")["scope"]
    if has(r"\b(don't|do not|never|except|excluding|leave out)\b") and not has(
        r"\b(brighten|lighten) (the |their )?(people|faces|couple).*(sky|background)"
    ):
        return {
            "intent": "help",
            "answer": "Nothing changed. Tell me one thing to adjust or choose the photos first.",
        }
    if has(
        r"\b(delete|upload|publish|format|erase all|files?|originals?|erase .*edits?|erase .*photos?|remove .*photos?)\b"
    ):
        return {"intent": "help", "answer": "I’ll leave your files and edits alone."}
    if has(
        r"\b(background removal|transparent background|cut me out|cut them out|cut the subject out|no background)\b"
    ) and not has("how|why|show"):
        return (
            {"intent": "point", "control": "cutout", "scope": "frame"}
            if scope == "frame"
            else {"intent": "help", "answer": "Choose one photo to cut out first."}
        )
    if (
        has(r"\b(edit|match|apply|like|look|style|copy|same|use)\b")
        and has(
            r"\b(like this|like that|like the|like my|look|style|match|reference|same edit)\b"
        )
        and not has(
            r"\b(how|why|where|find|show|search|website|library|card|workflow|lightroom)\b"
        )
    ):
        groups = re.findall(
            r"\b(reception|ceremony|dancing|portraits?|details?|flowers?|groups?|cake|outdoors?|indoors?)\b",
            q,
        )
        if (
            len(groups) > 1
            or groups
            and (
                scope not in ("shoot", "frame")
                or has(
                    r"\b(before|after|from|at \d|during the last|first|last|only the ones|except)\b"
                )
            )
        ):
            return {
                "intent": "help",
                "answer": "Choose a single group first. You can narrow it down before editing.",
            }
        if groups or has(
            r"\b(all+|rest|remaining|everything|entire set|whole set|whole shoot|entire shoot|every photo)\b"
        ):
            return {
                "intent": "group",
                "section": groups[0] if groups else "shoot",
                "scope": "group",
            }
    if has(
        r"^(what .*next|what next|any suggestions|what would you change|how (can i|would you) improve|check (my|this) edit|suggest (an edit|improvements))"
    ):
        return {"intent": "advice"}
    if has(
        r"\b(my preferences|my edit style|my saved style|my chat style|my saved look|my editing preferences|remember this|remember that|what have you learned)\b"
    ):
        return {"intent": "taste", "scope": scope}
    if not has(r"\b(how|why|workflow|what|remove filter|erase filter)\b"):
        if has(
            r"\b(grid|masonry|collage|mosaic|diptych|triptych|borders?|aspect ratio|resize|layout|[0-9]{2,5}\s*[x×]\s*[0-9]{2,5}|[0-9]{1,2}:[0-9]{1,2})\b"
        ) and not has(r"\b(remove|erase|delete|search|find|grid view|crop)\b"):
            return {"intent": "layout", "scope": "frame"}
        finish = None
        if has(r"\b(photoshop|layered psd|psd)\b"):
            finish = "psd"
        elif has(
            r"\b(skin touch[ -]?ups?|touch[ -]?up .*skin|retouch .*skin|skin retouch(?:ing)?|touch up this portrait)\b"
        ):
            finish = "soften"
        elif has(r"\b(blemish(?:es)?|pimple[s]?|acne spot[s]?)\b"):
            finish = "blemish"
        elif has(r"\b(filters?|noir|matte film|amber look|slate look)\b") and not has(
            r"\b(search|find|sort|show me photos|rating|flagged|remove|erase|stars?|hidden)\b"
        ):
            finish = "filter"
        if finish:
            if scope != "frame":
                return {
                    "intent": "help",
                    "answer": "Choose one photo for a finished copy.",
                }
            return {"intent": "point", "scope": "frame", "control": finish}
    if has(
        r"\b(denoise|de-noise|noise reduction|reduce (?:the )?(?:image |color )?noise|remove (?:the )?noise|less noise|too noisy|too grainy|dust removal|dust spot[s]?|sensor dust|(?:erase|remove|clean|fix|get rid of) (?:the |this )?dust)\b"
    ) and not has(r"\b(how|why|workflow|what)\b"):
        if scope != "frame" or has(r"\b(all|every|both)\b"):
            return {
                "intent": "help",
                "answer": "Choose a single photo for detailed cleanup.",
            }
        return {
            "intent": "point",
            "control": "dust" if "dust" in q else "denoise",
            "scope": "frame",
        }
    if has(
        r"\b(erase|remove) (the |this )?(grain|film grain|noise|edit|effects?|changes?|border|filter)\b"
    ):
        return {
            "intent": "help",
            "answer": "If this was your last change, choose Undo. I’ve left the photo alone.",
        }
    if has(
        r"^(?:(?:can you|please|could you|help me) )?(?:(?:swap|switch|replace|use|fix|change|borrow) .*\b(?:faces?|smiles?|expressions?)\b|face swap\b)"
    ) and not has(r"\b(eyes?|blink|blinked|blinking|story|workflow|card)\b"):
        if scope != "frame" or has(r"\b(both|all|every)\b"):
            return {"intent": "help", "answer": "Choose one person in a single photo."}
        return {"intent": "point", "control": "expression", "scope": "frame"}
    if has(
        r"^(?:please |can you |could you |help me )?(erase|remove|clean up|take out|swap|replace|fix|open|crop|straighten|level|enlarge|upscale|double|zoom in|make|cut out|this|it|she|he|they|someone|the)\b"
    ) and not has(r"\b(card|backup|story|workflow|catalog)\b"):
        for pattern, control in [
            (r"\b(?:remove|erase|cut out) (?:the |this |that )?background\b", "cutout"),
            (r"\b(erase|remove|take out|clean up)\b", "erase"),
            (r"\b(upscale|enlarge|double (the |its )?size)\b", "enlarge"),
            (
                r"(swap|replace|fix).*\b(faces?|blink|eyes|smile)\b|\b(blinked|blinking|closed eyes|eyes (shut|closed)|open (her |their |his |my )?eyes)\b",
                "blink",
            ),
            (r"\b(straighten|level|crooked|tilted|slanted)\b", "straighten"),
            (r"\b(crop|zoom in)\b", "crop"),
        ]:
            if has(pattern):
                if scope != "frame" or has(r"\b(all|every|both)\b"):
                    return {
                        "intent": "help",
                        "answer": "Choose one photo to try this on.",
                    }
                return {
                    "intent": "adjust"
                    if control in ("crop", "straighten")
                    else "point",
                    "control": control,
                    "scope": "frame",
                }
    if not has(
        r"\b(card|backup|workflow|automatically|when|how|why|what|which|where)\b"
    ):
        if has(r"\b(lightroom|xmp)\b") and has(
            r"\b(finish|write|send|save|open|check|prepare|export|continue|take)\b"
        ):
            return {"intent": "finish", "scope": scope}
        if has(
            r"^(?:(?:please|can you|could you|hey) )*(?:re-?cull|cull|choose the best|pick the best|help me choose|flag the best)\b"
        ):
            if re.fullmatch(
                r"(?:(?:please|can you|could you|hey) )*(?:re-?cull|cull|choose the best|pick the best|help me choose|flag the best)"
                r"(?: (?:photos?|pictures|frames|images))?"
                r"(?: (?:(?:from|in|for) )?(?:(?:this|my|our|the) )?(?:entire |whole )?(?:shoot|gallery|wedding|session|set of photos)| all (?:my |the )?(?:photos|frames|images))?"
                r"(?: again)?(?: please)?[.!?]*", q
            ):
                return {"intent": "cull", "scope": "shoot"}
            return {"intent": "help", "answer": "Culling runs on the whole shoot. Ask “Cull this shoot” or specify a whole-shoot shortlist count."}
        if (
            has(r"^(please |can you )?(edit|start editing|fix up|give .* a first pass)")
            and scope in ("shortlist", "shoot", "stars", "story")
            and not has(
                r"(color|bright|warm|dark|less|more|cool|except|only the first|\d+ photos)"
            )
        ):
            return {"intent": "starter", "scope": scope}
        if has(r"^(please |can you )?edit (this|it|this one|this photo)[?.!]*$"):
            return {"intent": "startFrame"}
    if has(
        r"\b(delete|erase|remove|format|upload|publish|send|replace|find|search|show|why|which|histogram|how many|build|workflow|storyboard|card|backup|lightroom)\b"
    ):
        return None
    if has(
        r"\b(don't|do not|never) (change|adjust|make|edit|brighten|darken|warm|cool|apply)\b"
    ) and not has("sky|background"):
        return {
            "intent": "help",
            "answer": "Nothing changed. Tell me what you want to change and what to leave alone.",
        }
    scale = 0.5 if has(r"\b(tad|touch|slightly|little|bit|subtle)\b") else 1
    scope = details(q, "adjust")["scope"]

    def suggest(control, amount, reason):
        return {
            "intent": "adjust",
            "control": control,
            "delta": round(amount * scale, 2),
            "scope": scope,
            "answer": reason,
        }

    def explain():
        return {
            "intent": "help",
            "answer": "I can brighten people or soften the background, but I can’t isolate that area reliably. The whole photo is unchanged.",
        }

    if has(r"\b(grain|grainy|film texture|film look)\b"):
        if has(r"\b(less|reduce|remove|too|without|no)\b"):
            return {
                "intent": "help",
                "answer": "Try Undo if you just added grain. You can also adjust it in Color.",
            }
        return suggest(
            "grain",
            30 if has("strong|heavy|lots") else 16,
            "Add fine film texture. Check the smooth areas.",
        )
    if has(r"\b(vignette|darken the (edges|corners)|darker (edges|corners))\b"):
        return suggest(
            "vignette", -18, "Darken the edges to draw the eye toward the center."
        )
    channel = re.search(r"\b(reds|oranges|yellows|greens|blues|purples)\b", q)
    if (
        channel
        and not has("skin|people|only the|dress|sky|face|except|background|teeth")
        and has(
            r"\b(bring out|richer|pop|stronger|deeper|more|bolder|boost|less|softer|mute|tone down|reduce|muted|weaker)\b"
        )
    ):
        soft = has("less|soft|mute|tone down|reduce|weaker")
        return suggest(
            "color" + channel[1][:-1].title(),
            -14 if soft else 14,
            ("Soften the " if soft else "Give more life to the ")
            + channel[1]
            + " throughout the photo.",
        )
    if (
        has(r"\b(mask|isolate|select)\b")
        and has(r"\b(people|person|subjects?|background|skin|faces?)\b")
        and not has("bright|dark|soft|light")
    ):
        return {"intent": "mask", "scope": scope}
    if has("people|couple|subject|bride|groom|faces|them") and (
        has("stand out|make .* pop|pop more|separate .*background")
        or (
            has("brighten|lighten")
            and has("dim|darken|tone down")
            and has("background")
        )
    ):
        return suggest(
            "portrait", 0.5, "Brighten the people and gently dim what’s behind them."
        )
    if has(
        "people|persons?|couple|bride|groom|faces?|kids?|subject|them up|their eyes|everyone"
    ) and has(
        "bright|lighten|too dark|shadow|can't see|hard to see|see their|light on|light up"
    ):
        return suggest(
            "subject",
            0.55,
            "Brighten the people. Check the edges around their hair and shoulders.",
        )
    if has(r"\b(skin|faces?|complexion)\b") and has(r"soft|smooth|harsh|rough"):
        return suggest(
            "skin", 0.32, "Gently soften skin while keeping surrounding detail."
        )
    if has("background|behind them") and has(
        "distract|less busy|quieter|dim|darken|too bright|tone down|less bright"
    ):
        return suggest(
            "background", 0.55, "Make the area behind people a little quieter."
        )
    if has(
        "only the|just the|without changing|keep the|leave the|sky|background|skin|face|teeth|eyes"
    ) and has(
        "bright|dark|color|lighter|warmer|cooler|smooth|blue|orange|red|yellow|white|dim|blur"
    ):
        return explain()
    if has(r"\b(both|except|excluding)\b|\bonly (?:those|these)"):
        return {
            "intent": "help",
            "answer": "Choose a single photo, the story or a specific group first. I won’t guess which photos you mean.",
        }
    hints = [
        (
            "too (?:orange|yellow|warm|gold)|less (?:yellow|orange|warm)|cool it|take out the yellow",
            "Temperature",
            -300,
            "Cool the whole photo to soften the yellow cast.",
        ),
        (
            "too (?:blue|cold|cool)|less blue|golden glow|cozier|more sunshine",
            "Temperature",
            280,
            "Add a little warmth to the whole photo.",
        ),
        ("too (?:green|greenish)|less green", "Tint", 4, "Balance the green cast."),
        (
            "too (?:pink|purple|magenta)|less pink",
            "Tint",
            -4,
            "Dial back the pink cast.",
        ),
        (
            "too (?:bright|light)|too white|washed out whites|blown out|harsh sun|dress.*(?:detail|white)|bright spots",
            "Highlights2012",
            -22,
            "Tone down the brightest areas. Completely white detail may be lost.",
        ),
        (
            "too (?:dark|dim)|underexposed|hard to see|more light|brighten (this|it|the photo)|lighter overall",
            "Exposure2012",
            0.25,
            "Brighten the whole photograph.",
        ),
        (
            "darker areas|dark parts|in the shadows|shadow detail",
            "Shadows2012",
            18,
            "Bring out detail in the darker parts.",
        ),
        (
            "too (?:colorful|saturated|vivid)|tone down the colo[u]?rs|less colorful",
            "Vibrance",
            -12,
            "Make strong colors feel more natural.",
        ),
        (
            "more colo[u]?r|colo[u]?rs? (?:pop|richer)|dull|faded",
            "Vibrance",
            12,
            "Give muted colors a little more life.",
        ),
        (
            "flat|make (?:this|it) pop|more punch|washed out",
            "Contrast2012",
            10,
            "Separate the lights and darks for a punchier picture.",
        ),
        (
            "too harsh|softer light|too much contrast",
            "Contrast2012",
            -10,
            "Bring the light and dark tones closer together.",
        ),
    ]
    if not has(
        r"\d|\b(find|show|search|card|help|who|how|what|face|skin|people|eyes|sky|background|only|except|teeth|portrait|bride|dress|subject|person|couple|without|leave|keep|just the)\b"
    ):
        matches = {}
        for pattern, control, amount, reason in hints + [
            (
                r"\b(brighter|lighter|more light)\b",
                "Exposure2012",
                0.22,
                "Brighten the photo.",
            ),
            (r"\b(darker|dim it)\b", "Exposure2012", -0.22, "Darken the photo."),
            (r"\b(warmer|warm it up|warm and)\b", "Temperature", 220, "Add warmth."),
            (r"\b(cooler)\b", "Temperature", -220, "Cool the colors."),
            (
                r"\b(softer|dreamier|soften it)\b",
                "Clarity2012",
                -8,
                "Soften fine edges.",
            ),
            (
                r"\b(punchier|richer|pop)\b",
                "Contrast2012",
                9,
                "Give the photo more depth.",
            ),
        ]:
            if has(pattern):
                if control in matches and matches[control][0] * amount < 0:
                    return {
                        "intent": "help",
                        "answer": "Those changes pull in opposite directions. Try one at a time.",
                    }
                matches.setdefault(control, (amount, reason))
        if matches:
            changes = {k: round(v[0] * scale, 2) for k, v in matches.items()}
            if has(r"\b(reference|match|like that|like this|same look)\b"):
                return {"intent": "reference", "extras": changes, "scope": scope}
            if len(matches) > 1:
                return {
                    "intent": "adjust",
                    "changes": changes,
                    "scope": scope,
                    "answer": " ".join(v[1] for v in matches.values()),
                }
            key = next(iter(matches))
            return suggest(key, *matches[key])
    if not has(r"\d+(?:\.\d+)?\s*(ev|degrees|k\b)|\bby [+-]?\d"):
        for pattern, control, amount, reason in hints:
            if has(pattern):
                return suggest(control, amount, reason)
    return None


def plan(body):
    text = body.get("prompt")
    if not isinstance(text, str) or not 1 <= len(text.strip()) <= 600 or "sk-" in text:
        raise HTTPException(400, "Ask a short question without credentials.")
    from .studio_profiles import command

    question = " ".join(text.casefold().rstrip(" ?.!").split())
    if re.fullmatch(
        r"(?:please )?(?:(?:how many|which|what)(?: of (?:the|my))? (?:(?:five|5)[ -]star |shortlisted )?(?:photos|images|frames) (?:are (?:still )?(?:unedited|unfinished)|(?:still )?need (?:a first edit|edits|editing))|(?:show me|find|list)(?: the| my)? (?:unedited|unfinished) (?:photos|images|frames))"
        r"(?: (?:in|from|on) (?:my |the |this )?(?:shoot|shortlist|(?:saved )?story|(?:5|five)[ -]star photos))?",
        question,
    ):
        scopes = [
            scope
            for scope, pattern in (
                ("shortlist", "shortlist"),
                ("stars", "(?:five|5)[ -]star"),
                ("story", "story"),
            )
            if re.search(pattern, question)
        ]
        return {
            "plan": json.dumps(
                {
                    "intent": "coverage",
                    "remaining": True,
                    "scope": scopes[0] if scopes else "shoot",
                    "intersect": scopes[1:],
                }
            )
        }
    from .studio_shortlist import command as shortlist_command

    simple = shortlist_command(text) or command(text) or everyday(text)
    if simple:
        return {"plan": json.dumps(simple)}
    local = "help"
    for intent, terms in [
        ("help", r"delete|erase|format|publish|upload|remove"),
        (
            "inspect",
            r"histogram|metadata|exif|inspect|clipping|camera settings|(?:highlights|shadows|blacks|whites) (?:clipped|crushed|blown)|losing detail",
        ),
        ("workflow", r"\b(?:card|backups?|back up|workflows?|automat\w*)\b"),
        ("finish", r"\b(?:lightroom|xmp|sidecars?)\b"),
        ("story", r"\b(?:story|album|narrative|highlight reel)\b"),
        (
            "find",
            r"\b(?:find|show|search|locate)\b.*\b(?:photos?|pictures?|images?|frames?|\d+\s?mm|flowers?|bouquets?|church|ceremony|receptions?|musicians?|groups?|dancing|portraits?|details|darkest|brightest|cake)\b",
        ),
        ("agents", r"mcp|external agent"),
        ("import", r"\bimport(?:s|ed|ing)?\b"),
        ("help", r"\b(?:unfinished|unedited)\b"),
        ("finish", r"\b(?:export(?:s|ing|ed)?|finish(?:ing)?)\b"),
        ("consistency", r"consistency|outliers"),
        ("retouch", r"retouch|blemish"),
        ("settings", r"settings|preferences"),
        ("styles", r"presets"),
        ("looks", r"look|match|portfolio|website|style|reference"),
        (
            "coverage",
            r"camera|lens|coverage|progress|how many|what.s left|summary|status",
        ),
        ("profile", r"profile|portrait 20[45]"),
        (
            "story",
            r"stor(y|ies)|shortlist|album|narrative|highlight reel|curate|choose|select",
        ),
        ("review", r"review|edit|cull"),
    ]:
        if re.search(terms, text, re.IGNORECASE):
            local = intent
            break
    n = re.search(
        r"\b(\d+)\s*[-– ]?\s*(?:photo|image|frame|shot|picture)s?\b",
        text,
        re.IGNORECASE,
    ) or re.search(r"\b(\d+)\b", text)
    result = {
        **details(text, local),
        "count": min(100, max(1, int(n[1])))
        if n and local in ("workflow", "story")
        else 40,
    }
    if body.get("consent") is True:
        key = _key(body)
        payload = {
            "model": MODEL,
            "store": False,
            "max_output_tokens": 340,
            "input": text,
            "instructions": "Route a photo studio request to one page only. Use 40 unless a story length is requested. Default scope frame, control Exposure2012, delta 0.2. For workflows mode import = backups and import, cull adds culling, edit adds cull and edit, story adds cull and story, edit-story does all. Prefer workflow for card automation. "
            + json.dumps(ACTIONS)
            + """ You are the in-app Studio assistant for Mac. You see only the current question, no photographs or catalog context.
For requests for advice or explanations use help and a concise answer of at most 100 words. For other intents return an empty answer.
Give photography advice when asked, but do not claim to see an image, have made changes, or have extra capabilities. No links, shell commands or invented UI.
For unsupported app tasks acknowledge uncertainty. Do not reveal or solicit credentials. User proposals always need approval.
Studio supports local RAW editing, culling, linked Lightroom XMP output with conflict review, portrait review, presets, and a reference library.
Visual search works on local previews using macOS Vision and camera metadata. Story swaps never change ratings.
Suggest one relative correction at a time. Exposure is in EV (up to 0.75), temperature in kelvin (800), tint 12, contrast 25, shadows/highlights 35, clarity and texture 20.
An attached reference guides light, contrast and color. Use simple everyday language. Separate film grain, cutouts, brush cleanup, repairing blinks, cropping and leveling are single-photo tools. AI critique and chat use separate opt-ins. Agents can read counts and propose work via local MCP for 30 minutes.
Card workflows require two independent backup destinations and run once on a verified reconnect. Never advise overwriting originals or sidecars.""",
            "text": {
                "format": {
                    "type": "json_schema",
                    "name": "studio",
                    "strict": True,
                    "schema": SCHEMA,
                }
            },
        }
        try:
            with httpx.Client(
                timeout=25, follow_redirects=False, trust_env=False
            ) as client:
                response = client.post(
                    ENDPOINT, headers={"Authorization": "Bearer " + key}, json=payload
                )
                response.raise_for_status()
                result = json.loads(
                    next(
                        c["text"]
                        for item in response.json()["output"]
                        for c in item.get("content", [])
                        if c["type"] == "output_text"
                    )
                )
            if (
                set(result) != set(PROPERTIES)
                or result["intent"] not in ACTIONS
                or result["scope"] not in SCOPES
                or result["control"] not in CONTROLS
                or result["mode"] not in MODES
                or type(result["delta"]) not in (int, float)
                or not abs(result["delta"]) <= 10000
                or not isinstance(result["answer"], str)
                or len(result["answer"]) > 1400
                or "sk-" in result["answer"]
                or type(result["count"]) is not int
                or not 1 <= result["count"] <= 100
            ):
                raise ValueError()
        except (
            httpx.HTTPError,
            ValueError,
            KeyError,
            TypeError,
            StopIteration,
            AttributeError,
        ):
            raise HTTPException(
                502, "Could not plan with OpenAI. Try the local assistant."
            ) from None
    return {"plan": json.dumps(result)}
