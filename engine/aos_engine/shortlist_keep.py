"""Explicit inclusions within one shortlist. Never use stars as training labels."""

import re
from collections import defaultdict


def resolve(engine, sid, frames, request, excluded):
    if not isinstance(request, dict):
        raise TypeError("Choose photos to keep.")
    source = request.get("source")
    if source in ("stars", "story") and request.keys() == {"source"}:
        if source == "stars":
            ids = [f["id"] for f in frames if f["rating"] == 5]
            message = "There are no five-star photos in this shoot."
        else:
            from . import studio_story

            try:
                ids = studio_story.read(engine, sid).get("selected", [])
            except (OSError, ValueError, AttributeError):
                raise RuntimeError("Reopen and check the saved story.") from None
            message = "Save a story for this shoot first."
    elif source in ("files", "photos") and request.keys() == {"source", "photos"}:
        ids = request["photos"]
        message = "Choose at least one photo to keep."
        if (
            not isinstance(ids, list)
            or len(ids) > 250
            or any(not isinstance(p, str) or not 1 <= len(p) <= 255 for p in ids)
        ):
            raise RuntimeError("Choose up to 250 distinct photos from this shoot.")
        if source == "files":
            names = defaultdict(list)
            for frame in frames:
                names[frame["filename"].casefold()].append(frame["id"])
            matches = [
                names[name.casefold()]
                for name in ids
                if re.fullmatch(r"[^/\\\x00-\x1f]+\.[a-zA-Z0-9]+", name)
            ]
            if len(matches) != len(ids) or any(len(m) != 1 for m in matches):
                raise RuntimeError(
                    "Each filename must match one photo in this shoot. "
                    "Check extensions or pin the photos individually."
                )
            ids = [m[0] for m in matches]
    else:
        raise RuntimeError("Choose a single group of photos to keep.")
    if not ids:
        raise RuntimeError(message)
    if (
        not isinstance(ids, list)
        or not all(isinstance(i, str) and i for i in ids)
        or len(set(ids)) != len(ids)
        or not set(ids).issubset(f["id"] for f in frames)
    ):
        raise RuntimeError("Check for missing or repeated photos in this shoot.")
    wanted = set(ids)
    if wanted & excluded:
        raise RuntimeError(
            "A required photo is marked to leave out. Clear that change first."
        )
    unavailable = sum(
        f["id"] in wanted
        and (bool(f["locked_manual"]) or f["cull_score"] is None)
        and f["pick"] != 1
        for f in frames
    )
    if unavailable:
        raise RuntimeError(
            f"Can’t include {unavailable} locked or unscored "
            f"{'photo' if unavailable == 1 else 'photos'}. Check those flags or scores first."
        )
    return wanted
