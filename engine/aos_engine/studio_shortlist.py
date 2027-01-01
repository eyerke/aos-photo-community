"""Route a whole-shoot delivery count to preview, separate from story length."""

import re

HELP = (
    "I can preview a shortlist for the whole shoot. Try “Shortlist 100 photos” "
    "or “Cull to 25% and keep my five stars.” For a narrative, ask for a photo story."
)
_COUNT = r"(?P<n>[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)(?P<unit> ?%| percent)?"
_SUBJECT = r"(?:the |this |my |our )?(?:entire |whole )?(?:shoot|gallery|wedding|session|set of photos)"
_ACTION = r"(?:shortlist|choose|select|pick|flag|keep|find|show me|give me|preview|make|create|build|curate)"
_TEMPLATE = re.compile(
    rf"(?:{_ACTION} (?:a |the |my )?(?:shortlist of )?(?:(?:best|top) |(?:exactly )|(?P<up>up to ))?"
    rf"|(?:cull|cut|trim|narrow|whittle|reduce) (?:{_SUBJECT}|this|it) (?:down )?to "
    rf"|cull (?:down )?to |(?:top|best) )"
    rf"{_COUNT}(?:-photo shortlist| (?:best |top )?(?:photos?|images?|frames?|shots?|pictures?))?"
    rf"(?: (?:from|in|of|across) {_SUBJECT})?"
    r"(?P<spread> with variety| with more variety| (?:spread (?:out )?)?(?:across|throughout|from) the (?:whole )?day| spread (?:out )?across the shoot| by score)?"
    r"(?P<eyes>,? (?:without (?:blinks|closed eyes)|(?:skip|avoid|skipping|avoiding) (?:blinks|closed eyes)))?"
)


_INCLUDE = re.compile(
    r"(?P<base>.+?)(?:,? (?:and (?:keep|include|protect|save)|including|keeping|but keep|include) )"
    r"(?:(?:all (?:of )?)?(?:my |the |our )?(?P<stars>(?:five|5)[ -]?stars?(?: (?:photos|shots|images|frames))?|5★)"
    r"|(?:all (?:of )?)?(?:my |the |our )?(?P<story>(?:saved )?story(?: photos)?)"
    r"|(?P<files>[\w.-]+\.[a-z0-9]{2,5}(?:(?:, (?:and )?| and )[\w.-]+\.[a-z0-9]{2,5})*))"
)


def command(text):
    q = " ".join(text.casefold().split()).rstrip("?!.,")
    q = re.sub(r"^(?:(?:please|can you|could you|hey|now) )+", "", q)
    include = _INCLUDE.fullmatch(q) if re.search(r"\d", q) else None
    keep = None
    # Explicit delivery targets only. Narrative lengths still use photo stories.
    base = include["base"] if include else q
    story = re.search(r" (?:that tell (?:the |our |their )?story|(?:using|with) (?:story mode|wedding moments)|with storytelling)$", base)
    if story:
        q = base[:story.start()]
    if include:
        if not story:
            q = include["base"]
        if include["files"]:
            names = re.split(r", (?:and )?| and ", include["files"])
            if len(set(names)) != len(names) or len(names) > 250:
                return {"intent": "help", "answer": HELP}
            keep = {"source": "files", "photos": names}
        else:
            keep = {"source": "stars" if include["stars"] else "story"}
        if not _TEMPLATE.fullmatch(q):
            return {"intent": "help", "answer": HELP}
    # Resolve a suggestion only after the local cull has finished.
    if re.fullmatch(
        r"(?:how many (?:photos|images|shots) should i (?:keep|deliver|flag)"
        r"|(?:suggest|recommend) (?:a |the )?(?:shortlist size|cull target|number of photos to keep)"
        r"|what(?:'s| is) (?:a |the )?(?:recommended|suggested) (?:shortlist size|cull target))"
        r"(?: (?:from|for|in) (?:this |the )?(?:shoot|gallery|wedding))?",
        q,
    ):
        return {
            "intent": "shortlistPreview",
            "scope": "shoot",
            "suggested": True,
            "count": 0,
            "percent": False,
            "exact": True,
            "spread": False,
            "avoidBlinks": False,
        }
    if re.fullmatch(r"give me (?:exactly )?[0-9,]+(?: ?%| percent)?", q):
        q += " photos"
    # Reserve explicit narrative requests and non-numeric actions for the existing routes.
    if (
        re.search(r"\d", q)
        and re.match(r"(?:cull|shortlist|give me|choose|select|keep|pick) ", q)
        and re.search(
            r"\b(?:and keep|including|and include|and protect|but keep|keeping)\b", q
        )
    ):
        return {"intent": "help", "answer": HELP}
    if not re.search(r"[0-9]", q) or re.search(
        r"\b(?:story|stories|narrative|album|highlight reel)\b", q
    ):
        return
    if not keep and re.fullmatch(
        r"(?:show me|find) (?:the |my )?\d+ (?:photos|images|frames|shots|pictures)", q
    ):
        return
    if re.match(
        r"(?:give me|make|create|build|preview|show me|find|reduce|keep) ", q
    ) and not re.search(
        r"\b(?:best|top|shortlist|images?|photos?|shots?|frames?|pictures?|gallery|wedding|shoot|variety|day|up to)\b|%",
        q,
    ):
        return
    parsed = _TEMPLATE.fullmatch(q)
    if not parsed:
        # Never silently widen a subset or dispatch a destructive compound command.
        if re.match(
            r"(?:(?:shortlist|cull|curate|narrow|whittle)\b|(?:choose|select|pick|flag) (?:the |my )?(?:top|best|exactly|up to|[0-9])"
            r"|(?:(?:give|show) me|find|keep|preview|build|create|make|trim|cut|reduce) "
            r"(?:the |my |a )?(?:top |best |shortlist|up to |exactly |\d+ (?:photos|images|frames|shots)\b)"
            r"|(?:best|top) \d+\b)",
            q,
        ):
            return {"intent": "help", "answer": HELP}
        return
    digits = parsed["n"].replace(",", "")
    if len(digits) > 7:
        return {"intent": "help", "answer": HELP}
    n = int(digits)
    percent = bool(parsed["unit"])
    spread = parsed["spread"] or ""
    timeline = any(word in spread for word in ("day", "spread"))
    variety = bool(parsed["up"] or "variety" in spread)
    if story and (variety or spread):
        return {"intent": "help", "answer": HELP}
    if not 1 <= n <= (100 if percent else 1_000_000) or (
        variety and ("exactly " in q or spread == " by score" or timeline)
    ):
        return {"intent": "help", "answer": HELP}
    return {
        "intent": "shortlistPreview",
        "scope": "shoot",
        "count": n,
        "percent": percent,
        "exact": not variety,
        "spread": timeline,
        "avoidBlinks": bool(parsed["eyes"]),
        **({"story": True} if story else {}),
        **({"wedding": True} if story and base.endswith("wedding moments") else {}),
        **({"mustKeep": keep} if keep else {}),
    }
