"""Reversible, local XMP handoff for a verified portrait batch."""
import errno
import json
import os
from pathlib import Path
import re
import shutil
import tempfile
import unicodedata
import uuid
from xml.etree import ElementTree as ET

from . import xmp
from .portrait_benchmark import digest
from .portrait_desk import _file, _folder, _hash, _locked, _replace, _sheet, _sidecar
from .rename import _move

CRS = xmp._q("crs", "")
EDIT = (CRS, xmp._q("aos", ""))
ORIENTATION = xmp._q("tiff", "Orientation")
SPACE_RESERVE = 16 * 1024 * 1024


class HandoffError(ValueError):
    """A short, actionable message safe to display in the review window."""


def _key(name):
    return unicodedata.normalize("NFC", name).casefold()


def _read(path):
    if not path.exists() and not path.is_symlink():
        return None
    if _file(path).stat().st_size > 64 * 1024 * 1024:
        raise HandoffError(f"{path.name} is too large to verify.")
    return path.read_bytes()


def _xml(packet):
    text = packet.decode("utf-8-sig")
    if "<!DOCTYPE" in text or "<!ENTITY" in text:
        raise ValueError("Unsupported XML declaration")
    xmp._register(text)
    root = ET.fromstring(text)
    return root, xmp._descriptions(root)


def _merge(prediction, previous):
    """Transfer whole develop structures, including curves, look and masks."""
    _, edits = _xml(prediction)
    if not any(k.startswith(CRS) for d in edits for k in [*d.attrib, *(c.tag for c in d)]):
        raise ValueError("Missing Camera Raw settings")
    if previous is None or prediction == previous:
        return prediction, False

    base, owners = _xml(previous)
    orientation = any(ORIENTATION in d.attrib or d.find(ORIENTATION) is not None for d in edits)
    def owned(tag):
        return tag.startswith(EDIT) or (orientation and tag == ORIENTATION)

    existing = False
    for owner in owners:
        for tag in list(owner.attrib):
            if owned(tag):
                existing |= tag.startswith(CRS)
                del owner.attrib[tag]
        for node in list(owner):
            if owned(node.tag):
                existing |= node.tag.startswith(CRS)
                owner.remove(node)
    for edit in edits:
        owners[0].attrib.update({k: v for k, v in edit.attrib.items() if owned(k)})
        owners[0].extend(c for c in edit if owned(c.tag))
    result = xmp._serialize(base).encode("utf-8")
    _xml(result)
    return result, existing


def _stamp(path):
    s = _file(path).stat()
    return s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns


def _inventory(source, records):
    by_name = {}
    for p in source.iterdir():
        if p.suffix.lower() in (".arw", ".xmp", ".acr"):
            by_name.setdefault(_key(p.name), []).append(p)
    pairs = []
    for r in records:
        raw = by_name.get(_key(r["name"]), [])
        if len(raw) != 1:
            raise HandoffError(f"Check the original for {r['name']}. It is missing or ambiguous.")
        raw = raw[0]
        target = raw.with_suffix(".xmp")
        choices = by_name.get(_key(target.name), [])
        if len(choices) > 1 or _key(raw.with_suffix(".acr").name) in by_name:
            raise HandoffError(f"Check {raw.name} for duplicate XMPs or a companion ACR file.")
        pairs.append((raw, choices[0] if choices else target))
    if len({_key(p.name) for _, p in pairs}) != len(records):
        raise HandoffError("Two originals share an XMP name.")
    return pairs


def _write_new(path, data):
    with path.open("xb", buffering=0) as f:
        try:
            if f.write(data) != len(data):
                raise OSError(errno.EIO, "Incomplete XMP write")
            os.fsync(f.fileno())
        except OSError:
            # Remove only our own incomplete output. A concurrent replacement
            # may already belong to Lightroom or another editor.
            if (not path.is_symlink() and path.exists()
                    and os.path.samestat(path.stat(), os.fstat(f.fileno()))
                    and data.startswith(path.read_bytes())):
                path.unlink()
            raise
    if digest(_file(path)) != _hash(data):
        raise HandoffError(f"Couldn’t verify the copy of {path.name}.")


def _sync(folder):
    fd = os.open(folder, os.O_RDONLY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _save(folder, log, phase):
    content = dict(log, phase=phase)
    payload = json.dumps(content, sort_keys=True).encode()
    data = json.dumps(dict(receipt=content, checksum=_hash(payload))).encode()
    _replace(folder / "Lightroom.json", data)
    _sync(folder)
    log["phase"] = phase


def _load(folder):
    data = _read(folder / "Lightroom.json")
    if data is None:
        return None
    document = json.loads(data)
    log = document["receipt"]
    if (_hash(json.dumps(log, sort_keys=True).encode()) != document["checksum"]
            or log["phase"] not in ("writing", "ready", "restoring", "restored")
            or not re.fullmatch("[a-f0-9]{32}", log["id"])):
        raise HandoffError("Check the Lightroom recovery record.")
    return log


def _backup(folder, log):
    return folder / ("Lightroom backup " + log["id"])


def _status(log):
    if not log or log["phase"] == "restored":
        return None
    items = log["items"]
    return dict(id=log["id"], state="ready" if log["phase"] == "ready" else "interrupted",
                total=len(items), backed=sum(i["before"] is not None and i["before"] != i["after"] for i in items),
                unchanged=sum(i["before"] == i["after"] for i in items))


def status(desk, key):
    return _status(_load(desk.folder(key)))


def reveal(desk, key, backup):
    folder = desk.folder(key)
    log = _load(folder)
    if not log or log["phase"] == "restored" or (not backup and str(desk.source(key)) != log["source"]):
        raise HandoffError("Reconnect the original export folder.")
    if backup:
        return _folder(_backup(folder, log))
    return _folder(Path(log["source"]))


def _hash_at(path):
    data = _read(path)
    return None if data is None else _hash(data)


def _conflict(target):
    return HandoffError(f"{target.name} changed outside Studio—Y. Your newer file was left alone.")


def _publish(temp, target, data):
    try:
        _move(temp, target)
    except OSError as error:
        if error.errno not in (errno.ENOTSUP, errno.EINVAL, errno.ENOSYS):
            raise
        # Some external volumes do not implement exclusive rename. Never
        # substitute an overwriting rename, even after a successful preflight.
        _write_new(target, data)


def _install(target, expected, data, work, index):
    """Withdraw the exact old bytes, then publish without clobbering a racing writer."""
    if _hash_at(target) != expected:
        raise _conflict(target)
    held = work / f"{index}.old"
    temp = work / f"{index}.new"
    if data is not None:
        _write_new(temp, data)
    try:
        if expected is not None:
            if held.exists() or held.is_symlink():
                raise HandoffError("A prior write needs recovery.")
            target.rename(held)
            if _hash_at(held) != expected:
                raise _conflict(target)
        if data is not None:
            _publish(temp, target, data)
        if _hash_at(target) != (None if data is None else _hash(data)):
            raise _conflict(target)
    except Exception:
        if held.is_file() and not target.exists():
            _move(held, target)
        raise
    finally:
        temp.unlink(missing_ok=True)
    held.unlink(missing_ok=True)


def _previous(backup, target, item):
    if item["before"] is None:
        return None
    data = _read(_folder(backup) / target.name)
    if data is None or _hash(data) != item["before"]:
        raise HandoffError(f"Backup verification failed for {target.name}.")
    return data


def _check_live(target, item, recovery):
    live = _hash_at(target)
    if live == item["after"] or (recovery and live in (None, item["before"])):
        return live
    raise _conflict(target)


def _undo(folder, source, log, pairs, stamps, progress, *, rollback=False):
    backup = _backup(folder, log)
    recovery = log["phase"] != "ready"
    work = source / (".studio-y-" + log["id"])
    entries = list(zip(pairs, log["items"], stamps, strict=True))
    # A normal restore must never partially roll back a batch with newer edits.
    for (raw, target), item, stamp in entries:
        if item["before"] == item["after"]:
            continue
        if item["name"] != target.name or _stamp(raw) != stamp:
            raise _conflict(target)
        _previous(backup, target, item)
        if not rollback:
            _check_live(target, item, recovery)
    work.mkdir(exist_ok=True, mode=0o700)
    _folder(work)
    _save(folder, log, "restoring")
    conflicts = []
    for i, ((raw, target), item, stamp) in enumerate(entries):
        if item["before"] == item["after"]:
            continue
        try:
            if _stamp(raw) != stamp:
                raise _conflict(raw)
            live = _check_live(target, item, recovery)
            # A hard stop can leave a verified old file in transit.
            for suffix in ("old", "new"):
                fragment = work / f"{i}.{suffix}"
                value = _hash_at(fragment)
                if value is not None:
                    if value not in (item["before"], item["after"]):
                        raise _conflict(target)
                    fragment.unlink()
            if live != item["before"]:
                _install(target, live, _previous(backup, target, item), work, i)
            if not rollback:
                progress(.75 + .24*(i+1)/len(entries), f"Restoring {i+1} of {len(entries)}")
        except (OSError, ValueError):
            conflicts.append(target.name)
    if conflicts:
        raise HandoffError(f"Check {conflicts[0]}. Your backups are safe. Restore again after resolving conflicts.")
    work.rmdir()
    _save(folder, log, "restored")
    return dict(state="restored", total=len(entries))


def _space(folder, size):
    if shutil.disk_usage(folder).free < size + SPACE_RESERVE:
        raise HandoffError("Free up space on the Mac or RAW drive, then try again.")


def _prepare(folder, source, pairs, records, confirm, staging):
    items, packets, conflicts = [], [], 0
    for (_, target), record in zip(pairs, records, strict=True):
        previous = _read(target)
        try:
            packet, existing = _merge(_sidecar(folder, record).read_bytes(), previous)
        except (ValueError, ET.ParseError, UnicodeError) as exc:
            raise HandoffError(f"Check {target.name}. Couldn’t safely combine the metadata and edit.") from exc
        item = dict(name=target.name, raw=record["raw"],
                    before=_hash(previous) if previous is not None else None, after=_hash(packet))
        if item["before"] != item["after"] and existing:
            conflicts += 1
        items.append(item)
        stage = staging / record["raw"]
        stage.write_bytes(packet)
        packets.append(stage)
    token = _hash(json.dumps([str(source), items], sort_keys=True).encode())
    if conflicts and confirm != token:
        return dict(state="confirm", conflicts=conflicts, token=token, total=len(items)), None
    # Allow a full volume allocation unit for each new or temporarily held file.
    block = max(os.statvfs(source).f_frsize, 4096)
    needed = max(p.stat().st_size for p in packets) + block
    for item, packet in zip(items, packets):
        if item["before"] is None:
            needed += packet.stat().st_size + block
    _space(source, needed)
    log = dict(id=uuid.uuid4().hex, source=str(source), items=items)
    backup = _backup(folder, log)
    changed = [(target, item) for (_, target), item in zip(pairs, items)
               if item["before"] is not None and item["before"] != item["after"]]
    _space(folder, sum(_file(p).stat().st_size + 4096 for p, _ in changed))
    if changed:
        backup.mkdir(mode=0o700)
        for target, item in changed:
            data = _read(target)
            if data is None or _hash(data) != item["before"]:
                raise _conflict(target)
            _write_new(backup / target.name, data)
        _sync(backup)
    return log, packets


def run(desk, key, revision, *, confirm=None, restore=None, progress=lambda value, message: None):
    """One batch, independent of the visible filter and of all approval decisions."""
    folder = desk.folder(key)
    source = desk.source(key)
    if not source:
        raise HandoffError("Reconnect the RAW folder and try again.")
    _folder(source)
    if source.resolve() in (folder.resolve(), (folder / "XMP").resolve()):
        raise HandoffError("Choose the original RAW folder.")
    # Serialise different reviews of the same folder as well as double-clicks.
    with _locked(source), _locked(folder), tempfile.TemporaryDirectory(dir=folder) as temp:
        review, current, *_ = _sheet(folder)
        if revision != current or review["profile"] not in desk.profiles()[0]:
            raise HandoffError("The review changed. Reopen it before exporting.")
        records = review["records"]
        pairs = _inventory(source, records)
        prior = active = _load(folder)
        if active and active["phase"] == "restored":
            active = None
        if active and (active["source"] != str(source)
                       or [i["raw"] for i in active["items"]] != [r["raw"] for r in records]):
            raise HandoffError("Reconnect the original export folder before restoring.")
        if active:
            for i, ((raw, target), item) in enumerate(zip(pairs, active["items"], strict=True)):
                name = item["name"]
                if Path(name).name != name or _key(name) != _key(target.name):
                    raise HandoffError("Check the recovery record and filenames.")
                # A power loss between withdrawal and publication can leave no
                # live directory entry to tell us the original extension case.
                if not target.exists() and not target.is_symlink():
                    pairs[i] = (raw, source/name)
                elif target.name != name:
                    raise _conflict(target)
        if restore and (not active or restore != active["id"]):
            raise HandoffError("This export changed. Reopen your review.")
        if active and not restore and active["phase"] != "ready":
            raise HandoffError("Restore the interrupted export before trying again.")
        stamps = []
        for i, ((raw, _), record) in enumerate(zip(pairs, records)):
            progress(.74*i/len(records), f"Checking RAW {i+1} of {len(records)}")
            stamp = _stamp(raw)
            if digest(raw) != record["raw"] or stamp != _stamp(raw):
                raise HandoffError(f"{raw.name} is different. Reconnect the original RAWs.")
            stamps.append(stamp)
        if restore:
            return _undo(folder, source, active, pairs, stamps, progress)
        if active:
            for (_, target), item in zip(pairs, active["items"]):
                _check_live(target, item, False)
                if item["before"] != item["after"]:
                    _previous(_backup(folder, active), target, item)
            return _status(active)
        progress(.75, "Checking metadata and backing up XMPs")
        log, packets = _prepare(folder, source, pairs, records, confirm, Path(temp))
        if packets is None:
            return log
        if (desk.source(key) != source or _inventory(source, records) != pairs
                or _sheet(folder)[1] != current or _load(folder) != prior):
            raise HandoffError("The review or folder changed. Try again.")
        for (raw, target), stamp, item in zip(pairs, stamps, log["items"]):
            if _stamp(raw) != stamp or _hash_at(target) != item["before"]:
                raise _conflict(target)
        work = source / (".studio-y-" + log["id"])
        _save(folder, log, "writing")
        try:
            work.mkdir(mode=0o700)
            for i, ((raw, target), stamp, item, packet) in enumerate(zip(pairs, stamps, log["items"], packets)):
                progress(.76 + .23*i/len(records), f"Saving XMP {i+1} of {len(records)}")
                if _stamp(raw) != stamp:
                    raise _conflict(raw)
                if item["before"] != item["after"]:
                    data = _file(packet).read_bytes()
                    if _hash(data) != item["after"]:
                        raise HandoffError("The staged edit changed.")
                    _install(target, item["before"], data, work, i)
            if _inventory(source, records) != pairs:
                raise HandoffError("The RAW folder changed while saving.")
            for (raw, target), item, stamp in zip(pairs, log["items"], stamps):
                if _stamp(raw) != stamp or _hash_at(target) != item["after"]:
                    raise _conflict(target)
            work.rmdir()
            _save(folder, log, "ready")
        except Exception as exc:
            try:
                _undo(folder, source, log, pairs, stamps, progress, rollback=True)
            except (OSError, ValueError) as failure:
                raise HandoffError("Export interrupted. Reconnect the drive and restore your XMPs.") from failure
            raise HandoffError("Export stopped. Previous XMPs were restored.") from exc
        return _status(log)
