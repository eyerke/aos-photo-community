"""Review and fill descriptive metadata without applying AOS develop or cull decisions."""
from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path
from xml.etree import ElementTree as ET

from aos_engine.xmp import (
    _IPTC, _append_keywords, _blank, _descriptions, _q, _register, _serialize,
    destination_revision, fill_iptc, find_sidecar, sidecar_name, validate_iptc, write_sidecar,
)

# Read only corresponding photo tags, not maker-note strings or preview images.
_EMBEDDED = {
    "creator": ("XMP-dc:Creator", "IPTC:By-line", "IFD0:Artist", "XMP-tiff:Artist"),
    "rights": ("XMP-dc:Rights", "IPTC:CopyrightNotice", "IFD0:Copyright", "XMP-tiff:Copyright"),
    "title": ("XMP-dc:Title", "IPTC:ObjectName"),
    "caption": ("XMP-dc:Description", "IPTC:Caption-Abstract", "IFD0:ImageDescription"),
    "city": ("XMP-photoshop:City", "IPTC:City"),
    "keywords": ("XMP-dc:Subject", "IPTC:Keywords"),
}


# ExifTool's exact tag selector returns only x-default for language alternatives.
_LOCALIZED = {"XMP-dc:Title", "XMP-dc:Description", "XMP-dc:Rights"}


def _read_tags(paths):
    tags = ["-" + tag + ("*" if tag in _LOCALIZED else "")
            for group in _EMBEDDED.values() for tag in group]
    for offset in range(0, len(paths), 40):
        batch = paths[offset:offset+40]
        try:
            proc = subprocess.run(["exiftool", "-j", "-G1", "-FileType", *tags, *batch],
                                  capture_output=True, timeout=60)
            rows = json.loads(proc.stdout)
        except (OSError, ValueError, subprocess.TimeoutExpired):
            continue
        if isinstance(rows, list):
            for row in rows:
                if (isinstance(row, dict) and row.get("SourceFile") in batch and row.get("File:FileType")
                        and not row.get("ExifTool:Error")):
                    yield row["SourceFile"], row


def _values(tags, field):
    for tag in _EMBEDDED[field]:
        if tag in _LOCALIZED:
            for key, text in tags.items():
                if key.startswith(tag + "-") and text is not None and str(text).strip():
                    yield str(text).strip()
        value = tags.get(tag)
        for item in value if isinstance(value, list) else [value]:
            if item is not None and str(item).strip():
                yield str(item).strip()


def _merge(original, tags, template):
    if original is None:
        root = _blank()
    else:
        _register(original)
        root = ET.fromstring(original)
    nodes = _descriptions(root)
    kept, additions = [], {}
    for key, value in template.items():
        if key == "keywords":
            continue
        prefix, local, *_ = _IPTC[key]
        tag = _q(prefix, local)
        if any(_values(tags, key)) or any(tag in n.attrib or n.find(tag) is not None for n in nodes):
            kept.append(key)
        else:
            additions[key] = value
    # Preserve embedded keyword items (including commas) as separate RDF values.
    if "keywords" in template:
        _append_keywords(nodes, _q("dc", "subject"), _values(tags, "keywords"))
        additions["keywords"] = template["keywords"]
    text, fields, words = fill_iptc(_serialize(root), additions)
    return text, fields, words, kept


def process(engine, shoot_id, body):
    action = body.get("action")
    ids = body.get("frame_ids")
    template = validate_iptc(body.get("metadata"))
    if action not in ("preview", "apply") or not template:
        raise ValueError("Choose an action and enter at least one IPTC field.")
    if not isinstance(ids, list) or not ids or not all(isinstance(i, str) and i for i in ids) or len(set(ids)) != len(ids):
        raise ValueError("Select photos once each.")
    tokens = body.get("tokens")
    if action == "apply" and (not isinstance(tokens, dict) or set(tokens) != set(ids)):
        raise ValueError("Review metadata changes before applying them.")
    beside = body.get("beside") is True
    frames = engine.list_frames(shoot_id)
    sources = {f["id"]: Path(f["path"]).absolute() for f in frames}
    if not set(ids).issubset(sources):
        raise ValueError("The selection changed. Reload the shoot.")
    stage = engine.root / "sidecars" / shoot_id / "metadata-only"
    backup = engine.root / "backups" / "xmp" / shoot_id
    paths = engine._sidecar_paths(frames, stage)
    revisions = {}
    for fid in ids:
        try:
            raw = sources[fid]
            if raw.is_file() and not raw.is_symlink():
                revisions[fid] = destination_revision(raw)
        except OSError:
            pass
    tags = dict(_read_tags([str(sources[fid]) for fid in revisions]))
    items, failures = [], []
    for fid in ids:
        raw = sources[fid]
        folder, shared = paths[fid]
        try:
            if shared:
                raise ValueError("Shared sidecar. Separate the originals before merging metadata.")
            if fid not in revisions or str(raw) not in tags:
                raise ValueError("Could not read embedded metadata. Check the original.")
            revision = revisions[fid]
            existing = find_sidecar(raw)
            if existing and existing.is_symlink():
                raise ValueError("Linked sidecar. Choose the original location.")
            original = existing.read_text(encoding="utf-8") if existing else None
            text, fields, words, kept = _merge(original, tags[str(raw)], template)
            # Staging is a snapshot of the adjacent metadata, isolated from
            # full develop sidecars. Never merge a previous AOS recipe into it.
            dest = (existing or raw.with_suffix(".xmp")) if beside else folder / sidecar_name(raw)
            if dest.is_symlink():
                raise ValueError("Linked destination. Check the sidecar folder.")
            digest = hashlib.sha256(dest.read_bytes()).hexdigest() if dest.is_file() else ""
            signature = [str(dest), revision, digest, template, fields, words, kept]
            token = hashlib.sha256(json.dumps(signature, sort_keys=True).encode()).hexdigest()
            if destination_revision(raw) != revision or (action == "apply" and tokens[fid] != token):
                raise ValueError("Metadata changed. Review this photo again.")
            if action == "apply" and (fields or words):
                write_sidecar(raw, text, beside=beside, staging_dir=folder, backup_dir=backup,
                              revision=revision, staged_digest=None if beside else digest)
            items.append(dict(id=fid, token=token, fields=fields, keywords=words, kept=kept, existing=dest.is_file() and bool(digest),
                              path=str(dest), changed=bool(fields or words)))
        except (OSError, ValueError, LookupError, ET.ParseError) as exc:
            failures.append(dict(frame_id=fid, error=str(exc)))
    return dict(items=items, failures=failures, staging_location=str(stage))
