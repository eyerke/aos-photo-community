"""Personal catalog keywords, deliberately separate from culling and export metadata."""
from collections import Counter
import hashlib
import json
import unicodedata

from fastapi import Depends, HTTPException
from pydantic import BaseModel, Field


class Selection(BaseModel):
    frame_ids: list[str] = Field(min_length=1, max_length=50000)


class Change(Selection):
    revision: str
    add: list[str] = Field(default_factory=list, max_length=64)
    remove: list[str] = Field(default_factory=list, max_length=64)
    reverse: bool = False


def _words(items):
    result = {}
    for raw in items:
        word = unicodedata.normalize("NFC", " ".join(raw.split()))
        if not word or len(word) > 80 or "," in word or any(unicodedata.category(c) in ("Cc", "Cs") for c in word):
            raise HTTPException(422, "Enter keywords of 1 to 80 characters, separated by commas.")
        result.setdefault(word.casefold(), word)
    return result


def _read(conn, shoot, ids):
    wanted = set(ids)
    if len(wanted) != len(ids):
        raise HTTPException(422, "Select each photo only once.")
    selected, suggestions = {}, Counter()
    rows = conn.execute("""SELECT f.id, k.words FROM frames f LEFT JOIN catalog_keywords k
        ON k.frame_id=f.id WHERE f.shoot_id=?""", (shoot,))
    for fid, data in rows:
        if fid not in wanted and not data:
            continue
        words = json.loads(data) if data else []
        if fid in wanted:
            selected[fid] = words
        suggestions.update(words)
    if len(selected) != len(wanted):
        raise HTTPException(409, "Some photos are unavailable. Check the selection again.")
    previous = conn.execute("SELECT changes FROM keyword_history WHERE shoot_id=?", (shoot,)).fetchone()
    history = json.loads(previous[0]) if previous else None
    return selected, suggestions, history


def _summary(selected, suggestions, history):
    counts, names = Counter(), {}
    for words in selected.values():
        normalized = _words(words)
        counts.update(normalized.keys())
        names.update(normalized)
    common = []
    seen = set()
    for word, _ in suggestions.most_common():
        key = word.casefold()
        if key not in names and key not in seen:
            common.append(word)
            seen.add(key)
            if len(common) == 12:
                break
    reversible = history and history["expected"] == selected
    payload = json.dumps([selected, history if reversible else None], sort_keys=True)
    return {
        "revision": hashlib.sha256(payload.encode()).hexdigest(),
        "keywords": [{"word": names[key], "count": counts[key]} for key in sorted(names)],
        "suggestions": common,
        "action": history["action"] if reversible else None,
        "affected": history["count"] if reversible else 0,
    }


def _apply(db, shoot, change):
    added, removed = _words(change.add), _words(change.remove)
    if added.keys() & removed.keys() or (change.reverse and (added or removed)):
        raise HTTPException(422, "Choose one action per keyword.")
    with db.transaction() as conn:
        original, suggestions, history = _read(conn, shoot, change.frame_ids)
        review = _summary(original, suggestions, history)
        if review["revision"] != change.revision:
            raise HTTPException(409, "Keywords changed. Reload to review the current values.")
        if change.reverse:
            if not review["action"]:
                raise HTTPException(409, "The previous change no longer matches this selection.")
            updated = history["restore"]
        else:
            updated = {}
            for fid, words in original.items():
                kept = {k: v for k, v in _words(words).items() if k not in removed}
                for key, word in added.items():
                    kept.setdefault(key, word)
                if len(kept) > 64:
                    raise HTTPException(422, "A photo can have up to 64 personal keywords.")
                updated[fid] = list(kept.values())
        changed = [fid for fid in updated if updated[fid] != original[fid]]
        if changed:
            conn.executemany("""INSERT OR REPLACE INTO catalog_keywords(frame_id, words) VALUES (?,?)""",
                             ((fid, json.dumps(updated[fid], ensure_ascii=False)) for fid in changed if updated[fid]))
            conn.executemany("DELETE FROM catalog_keywords WHERE frame_id=?",
                             ((fid,) for fid in changed if not updated[fid]))
            action = "Redo" if change.reverse and review["action"] == "Undo" else "Undo"
            history = dict(expected=updated, restore=original, action=action, count=len(changed))
            conn.execute("INSERT OR REPLACE INTO keyword_history(shoot_id,changes) VALUES (?,?)",
                         (shoot, json.dumps(history, ensure_ascii=False)))
            for fid in changed:
                suggestions.subtract(original[fid])
                suggestions.update(updated[fid])
        return {**_summary(updated, +suggestions, history), "changed": len(changed)}


def register_keywords(app, guard):
    db = app.state.engine.db
    db.execute("CREATE TABLE IF NOT EXISTS catalog_keywords(frame_id TEXT PRIMARY KEY, words TEXT NOT NULL)")
    db.execute("CREATE TABLE IF NOT EXISTS keyword_history(shoot_id TEXT PRIMARY KEY, changes TEXT NOT NULL)")
    db.execute("""CREATE TRIGGER IF NOT EXISTS remove_catalog_keywords AFTER DELETE ON frames BEGIN
        DELETE FROM catalog_keywords WHERE frame_id=OLD.id;
        DELETE FROM keyword_history WHERE shoot_id=OLD.shoot_id;
        END""")

    @app.post("/shoots/{shoot}/keywords/review")
    def review(shoot: str, body: Selection, engine=Depends(guard)):
        with engine.db.transaction() as conn:
            return _summary(*_read(conn, shoot, body.frame_ids))

    @app.post("/shoots/{shoot}/keywords")
    def update(shoot: str, body: Change, engine=Depends(guard)):
        return _apply(engine.db, shoot, body)
