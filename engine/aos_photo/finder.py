"""Library-wide photo lookup without reading image files or model vectors."""
import json
import sqlite3
import unicodedata
from contextlib import closing
from typing import Literal

from fastapi import Depends
from pydantic import BaseModel, Field

PAGE = 48


class Filters(BaseModel):
    text: str = Field("", max_length=160)
    stars: int = Field(0, ge=0, le=5)
    flag: Literal["all", "picked", "rejected", "unflagged"] = "all"
    label: Literal["", "Red", "Yellow", "Green", "Blue", "Purple"] = ""
    offset: int = Field(0, ge=0, le=2147483647)


def _fold(value):
    return unicodedata.normalize("NFC", value).casefold()


def search(db, filters):
    clauses, args = [], []
    if filters.stars:
        clauses.append("f.rating >= ?")
        args.append(filters.stars)
    if filters.flag != "all":
        clauses.append("coalesce(f.pick,0) = ?")
        args.append({"picked": 1, "rejected": -1, "unflagged": 0}[filters.flag])
    if filters.label:
        clauses.append("f.label = ?")
        args.append(filters.label)
    terms = _fold(filters.text).split()

    def matches(fields, keywords):
        if keywords and "\\" in keywords:
            try:
                keywords = " ".join(json.loads(keywords))
            except (TypeError, ValueError):
                pass
        haystack = _fold(fields + "\n" + (keywords or ""))
        return all(term in haystack for term in terms)

    if terms:
        clauses.append("""photo_matches(s.name || char(10) || f.filename || char(10) ||
            coalesce(f.camera,'') || char(10) || coalesce(f.lens,'') || char(10) ||
            coalesce(f.captured_at,''), f.keywords)""")
    # Both queries use the same read snapshot. A separate WAL reader keeps the
    # engine's write lock available for concurrent review decisions.
    source = """ FROM shoots s CROSS JOIN frames f INDEXED BY idx_photo_finder
                 WHERE f.shoot_id=s.id AND s.id NOT IN (SELECT shoot_id FROM jobs
                 WHERE kind='import' AND status='running' AND shoot_id IS NOT NULL)"""
    if clauses:
        source += " AND " + " AND ".join(clauses)
    page = """SELECT f.id, f.shoot_id, f.filename, s.name AS shoot, f.rating,
              f.pick, f.label, f.camera, f.lens, f.captured_at""" + source + """
              ORDER BY s.created_at DESC, s.id DESC, f.sort_index, f.filename, f.id
              LIMIT ? OFFSET ?"""
    with closing(sqlite3.connect(db.path, timeout=5)) as conn:
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA query_only=ON")
        conn.create_function("photo_matches", 2, matches, deterministic=True)
        conn.execute("BEGIN")
        total = conn.execute("SELECT count(*)" + source, args).fetchone()[0]
        offset = min(filters.offset, max(0, (total - 1) // PAGE * PAGE))
        rows = conn.execute(page, [*args, PAGE, offset]) if total else []
        return {"total": total, "offset": offset, "items": [dict(row) for row in rows]}


def register_finder(app, guard):
    db = app.state.engine.db
    db.execute("CREATE INDEX IF NOT EXISTS idx_finder_shoots ON shoots(created_at DESC,id DESC)")
    db.execute("""CREATE INDEX IF NOT EXISTS idx_photo_finder ON frames(
               shoot_id,sort_index,filename,id,rating,pick,label,camera,lens,captured_at,keywords)""")

    @app.post("/library/photos")
    def find_photos(filters: Filters, engine=Depends(guard)):
        return search(engine.db, filters)
