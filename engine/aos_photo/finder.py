"""Library-wide photo lookup without reading image files or model vectors."""
import json
import re
import sqlite3
import unicodedata
from contextlib import closing
from functools import lru_cache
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

    @lru_cache(maxsize=256)
    def personal_text(data):
        return " ".join(json.loads(data)) if data else ""

    def matches(fields, keywords, personal):
        if keywords and "\\" in keywords:
            try:
                keywords = " ".join(json.loads(keywords))
            except (TypeError, ValueError):
                pass
        haystack = _fold(fields + "\n" + (keywords or "") + "\n" + personal_text(personal))
        return all(term in haystack for term in terms)

    # Long digit runs survive case folding and NFC. Let SQLite skip the
    # Python callback for unrelated rows, including during a card import.
    # Escaped JSON may contain digits encoded as Unicode escapes.
    digits = max(re.findall("[0-9]{4,}", filters.text), key=len, default="")
    if digits:
        clauses.append("""(instr(f.filename, ?) OR instr(s.name, ?) OR instr(f.camera, ?)
                       OR instr(f.lens, ?) OR instr(f.captured_at, ?) OR instr(f.keywords, ?)
                       OR instr(k.words, ?) OR instr(f.keywords, char(92)) OR instr(k.words, char(92)))""")
        args.extend([digits] * 7)
    if terms:
        clauses.append("""photo_matches(s.name || char(10) || f.filename || char(10) ||
            coalesce(f.camera,'') || char(10) || coalesce(f.lens,'') || char(10) ||
            coalesce(f.captured_at,''), f.keywords, k.words)""")
    # Both queries use the same read snapshot. A separate WAL reader keeps the
    # engine's write lock available for concurrent review decisions.
    source = " FROM shoots s CROSS JOIN frames f INDEXED BY idx_photo_finder"
    if terms:
        source += " LEFT JOIN catalog_keywords k ON k.frame_id=f.id"
    source += """ WHERE f.shoot_id=s.id AND s.id NOT IN (SELECT shoot_id FROM jobs
                 WHERE kind='import' AND status='running' AND shoot_id IS NOT NULL)"""
    if clauses:
        source += " AND " + " AND ".join(clauses)
    order = " ORDER BY s.created_at DESC, s.id DESC, f.sort_index, f.filename, f.id"
    # Materialize only ordered row IDs for text searches. This avoids repeated
    # Unicode matching for both the count and a deep page of results.
    with closing(sqlite3.connect(db.path.resolve().as_uri() + "?mode=ro", uri=True, timeout=5)) as conn:
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA temp_store=MEMORY")
        conn.create_function("photo_matches", 3, matches, deterministic=True)
        conn.execute("BEGIN")
        if terms:
            conn.execute("CREATE TEMP TABLE matches AS SELECT f.rowid AS rid" + source + order, args)
            total = conn.execute("SELECT count(*) FROM matches").fetchone()[0]
            ids = "SELECT rid FROM matches ORDER BY rowid LIMIT ? OFFSET ?"
            args = []
        else:
            total = conn.execute("SELECT count(*)" + source, args).fetchone()[0]
            ids = "SELECT f.rowid" + source + order + " LIMIT ? OFFSET ?"
        offset = min(filters.offset, max(0, (total - 1) // PAGE * PAGE))
        page = """SELECT f.id, f.shoot_id, f.filename, s.name AS shoot, f.rating,
                  f.pick, f.label, f.camera, f.lens, f.captured_at, k.words
                  FROM frames f JOIN shoots s ON s.id=f.shoot_id
                  LEFT JOIN catalog_keywords k ON k.frame_id=f.id
                  WHERE f.rowid IN (""" + ids + ")" + order
        rows = conn.execute(page, [*args, PAGE, offset]) if total else []
        items = [dict(row) for row in rows]
        for item in items:
            item["personal_keywords"] = json.loads(item.pop("words") or "[]")
        return {"total": total, "offset": offset, "items": items}


def register_finder(app, guard):
    db = app.state.engine.db
    db.execute("CREATE INDEX IF NOT EXISTS idx_finder_shoots ON shoots(created_at DESC,id DESC)")
    db.execute("""CREATE INDEX IF NOT EXISTS idx_photo_finder ON frames(
               shoot_id,sort_index,filename,id,rating,pick,label,camera,lens,captured_at,keywords)""")

    @app.post("/library/photos")
    def find_photos(filters: Filters, engine=Depends(guard)):
        return search(engine.db, filters)
