"""Preview and journal an explicit batch rename. Never overwrite a destination."""
import ctypes
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import threading

from .raw_decode import RAW_SUFFIXES, JPEG_SUFFIXES, content_hash, file_hash, file_identity

_lock = threading.Lock()


def _move(src, dst):
    libc = ctypes.CDLL(None, use_errno=True)
    if sys.platform == "darwin":
        failed = libc.renamex_np(os.fsencode(src), os.fsencode(dst), 4)
    elif sys.platform == "linux" and hasattr(libc, "renameat2"):
        failed = libc.renameat2(-100, os.fsencode(src), -100, os.fsencode(dst), 1)
    else:
        raise ValueError("This volume does not support safe exclusive renames.")
    if failed:
        code = ctypes.get_errno()
        raise OSError(code, os.strerror(code), str(dst))


def _stamp(p):
    resolved = p.resolve(strict=True)
    alias = sys.platform == "darwin" and p.parts[1:2] in (("var",), ("tmp",)) and resolved == Path("/private") / p.relative_to("/")
    if p.is_symlink() or (resolved != p and not alias) or not p.is_file():
        raise ValueError("Check for missing files or symbolic links.")
    return list(file_identity(p)[:4])  # rename changes ctime


def _plan(db, sid, body):
    prefix = str(body.get("prefix") or "").strip()
    start = body.get("start", 1)
    if not re.fullmatch(r"[\w][\w -]{0,47}", prefix) or type(start) is not int or not 1 <= start <= 999999999:
        raise ValueError("Use a short name with letters, numbers, spaces or dashes and a positive start number.")
    wanted = body.get("ids")
    if not isinstance(wanted, list) or not wanted:
        raise ValueError("Choose photos first.")
    ids = set(wanted)
    rows = db.query("SELECT id,path,file_hash,is_retouched_copy FROM frames WHERE shoot_id=? ORDER BY sort_index,filename", (sid,))
    rows = [r for r in rows if r["id"] in ids]
    if len(rows) != len(wanted):
        raise ValueError("Selection changed. Review the photos again.")
    root = Path(db.query_one("SELECT path FROM shoots WHERE id=?", (sid,))["path"]).resolve(strict=True)
    plans, dirs = [], {}
    for index, r in enumerate(rows, start):
        src = Path(r["path"])
        _stamp(src)
        if (not src.resolve(strict=True).is_relative_to(root) or src.suffix.lower() not in RAW_SUFFIXES | JPEG_SUFFIXES
                or r["is_retouched_copy"] or not r["file_hash"]
                or (content_hash(src) if r["file_hash"].startswith("sha256:") else file_hash(src)) != r["file_hash"]):
            raise ValueError("Check original files and exclude retouched copies.")
        if db.query_one("SELECT id FROM frames WHERE path=? AND id<>?", (str(src),r["id"])):
            raise ValueError("An original is also used elsewhere in this library.")
        if src.parent not in dirs:
            stems = {}
            for item in src.parent.iterdir():
                if not item.name.startswith("._"):
                    stems.setdefault(item.stem.casefold(), []).append(item)
            dirs[src.parent] = stems
        stems = dirs[src.parent]
        related = stems[src.stem.casefold()]
        if len(related)>2 or any(p != src and p.suffix.lower()!=".xmp" for p in related):
            raise ValueError("A photo shares its name with another file. Separate companion files first.")
        stem = f"{prefix}-{index:04d}"
        if stem.casefold() in stems:
            raise ValueError(f"{stem} already exists. Choose a different prefix or number.")
        for p in sorted(related):
            plans.append([r["id"] if p==src else None,str(p),str(p.with_name(stem+p.suffix)),_stamp(p)])
    return plans


def _summary(plan):
    return {"token":hashlib.sha256(json.dumps(plan).encode()).hexdigest(),
            "names":[[Path(a).name, Path(b).name] for fid,a,b,_ in plan if fid],
            "sidecars":sum(not p[0] for p in plan)}


def _restore(plan):
    for _,a,b,stamp in reversed(plan):
        src, dst = Path(a), Path(b)
        if src.exists() and _stamp(src)==stamp:
            continue
        if _stamp(dst)!=stamp:
            raise ValueError("Files changed. Check the affected folder before recovery.")
        _move(dst,src)


def rename_batch(engine, sid, body):
    db = engine.db
    key = "rename:"+sid
    action = body.get("action")
    with _lock, engine._sidecar_lock:
        saved = engine._setting(key,None)
        if action=="status":
            return {"state":saved["state"], **_summary(saved["plan"])} if saved else {"state":"ready"}
        if action=="preview" and not saved:
            return _summary(_plan(db,sid,body))
        if body.get("confirm") is not True:
            raise ValueError("Confirm the reviewed file changes.")
        if saved and saved["state"]=="pending" and action=="recover":
            _restore(saved["plan"])
            engine._put_setting(key,saved["prior"])
            return {"state":"recovered"}
        if saved and saved["state"]=="done" and action=="keep" and body.get("token")==_summary(saved["plan"])["token"]:
            engine._put_setting(key,None)
            return {"state":"ready"}
        if action=="undo" and saved and saved["state"]=="done":
            plan = [[fid,b,a,stamp] for fid,a,b,stamp in saved["plan"]]
            token = _summary(saved["plan"])["token"]
        elif action=="apply" and not saved:
            plan = _plan(db,sid,body)
            token = _summary(plan)["token"]
        else:
            raise ValueError("Reopen rename to check the latest batch.")
        if token != body.get("token"):
            raise ValueError("The reviewed files changed. Preview again.")
        if action=="undo":
            parents = {}
            for _,a,b,_ in plan:
                src = Path(a)
                if src.parent not in parents:
                    parents[src.parent] = {}
                    for entry in src.parent.iterdir():
                        parents[src.parent].setdefault(entry.stem.casefold(),set()).add(str(entry))
            sources = {row[1] for row in plan}
            for _,a,b,_ in plan:
                stems = parents[Path(a).parent]
                if stems.get(Path(b).stem.casefold()) or stems.get(Path(a).stem.casefold(),set()) - sources:
                    raise ValueError("A companion file changed. Check the folder before undo.")
        for _,a,b,stamp in plan:
            if _stamp(Path(a))!=stamp or os.path.lexists(b):
                raise ValueError("A file changed or a destination is occupied.")
        engine._put_setting(key,dict(state="pending",plan=plan,prior=saved))
        try:
            with db.transaction() as conn:
                if conn.execute("SELECT 1 FROM jobs WHERE shoot_id=? AND status IN ('running','queued')",(sid,)).fetchone():
                    raise ValueError("Wait for processing to finish.")
                for fid,a,b,stamp in plan:
                    if _stamp(Path(a))!=stamp:
                        raise ValueError("A file changed during rename.")
                    _move(Path(a),Path(b))
                    if fid and conn.execute("UPDATE frames SET filename=?, path=? WHERE id=? AND path=? AND shoot_id=?",
                                            (Path(b).name,b,fid,a,sid)).rowcount!=1:
                        raise ValueError("The library changed during rename.")
                history = dict(state="done",plan=plan) if action=="apply" else None
                conn.execute("UPDATE settings SET value=? WHERE key=?",(json.dumps(history),key))
        except Exception:
            _restore(plan)
            engine._put_setting(key,saved)
            raise
    return {"state":"done" if history else "ready"}
