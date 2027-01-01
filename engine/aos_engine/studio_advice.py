"""Local, explainable suggestions and deliberate, reversible style choices."""

import json
import time

import numpy as np
from PIL import Image

from . import studio_story as story
from .studio_edits import LIMITS, fingerprint
from .studio_match import signature


# Only persist a single, specifically approved change. No text or image history.
class Taste:
    def __init__(self, e):
        self.e = e
        e.db.execute("""CREATE TABLE IF NOT EXISTS studio_taste (
            version INTEGER PRIMARY KEY, snapshot TEXT NOT NULL, prior INTEGER NOT NULL)""")

    @staticmethod
    def latest(db):
        row = db.execute(
            "SELECT * FROM studio_taste ORDER BY version DESC LIMIT 1"
        ).fetchone()
        if not row:
            return {"version": 0, "items": {}, "prior": 0}
        return {
            "version": row["version"],
            "items": json.loads(row["snapshot"]),
            "prior": row["prior"],
        }

    def request(self, sid, body):
        if not self.e.get_shoot(sid):
            raise ValueError("Open a shoot first.")
        action = body.get("action")
        with self.e.db.transaction() as db:
            state = self.latest(db)
            if action == "read":
                return state
            if (
                type(body.get("version")) is not int
                or body["version"] != state["version"]
            ):
                raise ValueError("Your preferences changed. Open them again.")
            items = state["items"]
            prior = state["version"]
            if action in ("offer", "remember"):
                row = db.execute(
                    "SELECT plan FROM studio_changes WHERE shoot=? AND token=?",
                    (sid, body.get("token")),
                ).fetchone()
                if not row:
                    raise ValueError(
                        "Apply a change first. Restored edits aren’t saved as preferences."
                    )
                item = next(
                    (r for r in json.loads(row[0]) if r["frame"] == body["frame"]), None
                )
                raw = db.execute(
                    "SELECT * FROM predictions WHERE frame_id=? AND shoot_id=?",
                    (body["frame"], sid),
                ).fetchone()
                if (
                    not item
                    or not raw
                    or item.get("restore")
                    or item.get("local")
                    or item.get("grade")
                    or item.get("geometry")
                    or fingerprint(dict(raw)) != item["after"]
                ):
                    raise ValueError(
                        "Choose a recent brightness, color or detail change."
                    )
                key = body["control"]
                if key not in LIMITS:
                    raise ValueError("Choose one change to remember.")

                def get(which):
                    return next(
                        (
                            r["value"]
                            for r in json.loads(item[which])
                            if r["name"] == key
                        ),
                        0,
                    )

                delta = round(get("new") - get("old"), 2)
                if not 0 < abs(delta) <= LIMITS[key]:
                    raise ValueError("Choose a change from this edit.")
                if action == "offer":
                    return dict(**state, control=key, delta=delta)
                if body.get("delta") != delta:
                    raise ValueError("Review the amount first.")
                items[key] = {
                    "delta": delta,
                    "shoot": sid,
                    "frame": item["frame"],
                    "when": int(time.time()),
                }
            elif action == "reset":
                items = {}
            elif action == "rollback" and prior:
                row = db.execute(
                    "SELECT * FROM studio_taste WHERE version=?", (state["prior"],)
                ).fetchone()
                items = json.loads(row["snapshot"]) if row else {}
                prior = row["prior"] if row else 0
            else:
                raise ValueError("Choose a preference to review.")
            if body.get("confirm") is not True:
                raise ValueError("Confirm first.")
            db.execute(
                "INSERT INTO studio_taste VALUES(?,?,?)",
                (state["version"] + 1, json.dumps(items), prior),
            )
            return self.latest(db)


def advice(e, sid, fid):
    frame = e.get_frame(fid)
    if (
        not frame
        or frame.get("shoot_id") != sid
        or frame["pick"] == -1
        or frame.get("misfire")
    ):
        raise ValueError("Choose a photo you’re keeping.")

    def fetch():
        return e.db.query_one(
            "SELECT * FROM predictions WHERE frame_id=? AND shoot_id=?", (fid, sid)
        )

    raw = fetch()
    if not raw:
        raise ValueError("Start an edit first.")
    rows = json.loads(raw["sliders_json"])
    blocked = frame.get("inbound_json") or any(r.get("native_finish") for r in rows)
    allowed = {
        r["name"]
        for r in rows
        if not blocked
        and not r.get("locked")
        and r.get("override") is None
        and not str(r.get("source")).startswith("manual")
    }
    with Image.open(story.paths(e, frame)) as image:
        sample = image.convert("RGB")
        sample.thumbnail((480, 480))
        info = signature(sample)
        rgb = np.asarray(sample, dtype=float) / 255
    if fingerprint(fetch() or {}) != fingerprint(raw):
        raise ValueError("This photo changed. Check again.")
    y = rgb @ np.array([0.2126, 0.7152, 0.0722])
    blown = float(np.mean(y > 0.982))
    black = float(np.mean(y < 0.025))
    candidates = []

    def add(weight, key, delta, why, try_it):
        if key in allowed:
            candidates.append(
                (weight, {"control": key, "delta": delta, "text": why, "label": try_it})
            )

    if blown > 0.018:
        add(
            5,
            "Highlights2012",
            -16,
            f"{blown:.0%} of the photo is nearly white. Check the bright edges. Pure white areas may have lost detail.",
            "Soften bright areas",
        )
    if info["mid"] < 0.27 and info["hi"] > 0.78:
        add(
            4,
            "Shadows2012",
            14,
            "The dark areas are hard to see, and the brightest ones already stand out.",
            "Bring out dark detail",
        )
    elif info["mid"] < 0.24 and info["hi"] < 0.76:
        add(
            3,
            "Exposure2012",
            0.18,
            "Most of the picture is dark. If that’s the mood you want, keep it.",
            "Try a little more light",
        )
    if black > 0.07:
        add(
            3,
            "Shadows2012",
            12,
            f"{black:.0%} of the picture is nearly black. Look for detail you want to keep.",
            "Lighten dark areas",
        )
    if info["hi"] - info["lo"] < 0.39 and info["mid"] > 0.27:
        add(
            2,
            "Contrast2012",
            7,
            "Lights and darks are close together. A little more separation may help things stand out.",
            "Add a little depth",
        )
    if info["neutral"] and not info["mono"] and abs(info["warm"]) > 0.077:
        warm = info["warm"] > 0
        add(
            1,
            "Temperature",
            -160 if warm else 160,
            "Pale areas lean "
            + ("golden" if warm else "blue")
            + ". Keep that if it suits the light.",
            "Cool it slightly" if warm else "Warm it slightly",
        )
    return (
        max(candidates, key=lambda x: x[0])[1]
        if candidates
        else {
            "text": "I don’t see a clear change to suggest. Check the faces and edges at full size before you finish."
        }
    )
