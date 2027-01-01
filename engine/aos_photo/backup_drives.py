"""Best-effort macOS storage relationships. Never infer independence from paths."""
from __future__ import annotations

from pathlib import Path
import plistlib
import re
import subprocess
import sys
from xml.parsers.expat import ExpatError


def _inventory(*args):
    # Listing all devices avoids slow per-volume media probes. Do not pass
    # folder names to the shell or persist the user's partition inventory.
    raw = subprocess.check_output(["/usr/sbin/diskutil", "list", "-plist", *args],
                                  stderr=subprocess.DEVNULL, timeout=.8)
    return plistlib.loads(raw)


def _device_names(devices):
    # On Darwin st_dev maps to the block device's st_rdev, including the
    # writable Data volume used by firmlinks under /Users and /private.
    mapping = {}
    for path in Path("/dev").glob("disk[0-9]*"):
        try:
            device = path.stat().st_rdev
        except OSError:
            continue  # media can disappear during enumeration
        if device and device in devices:
            mapping[device] = path.name
    return [mapping.get(device) for device in devices]


def _whole(name):
    match = re.fullmatch(r"(disk[0-9]+)(?:s[0-9]+)*", name or "")
    return match[1] if match else None


def _resolve(names, inventory, physical):
    """Resolve APFS stores, including multi-store containers and snapshots."""
    disks = {row["DeviceIdentifier"]: row for row in inventory["AllDisksAndPartitions"]}
    hardware = {row["DeviceIdentifier"] for row in physical["AllDisksAndPartitions"]}
    labels = {}
    for disk in disks.values():
        for item in [disk, *disk.get("Partitions", []), *disk.get("APFSVolumes", [])]:
            name = item.get("VolumeName")
            if isinstance(name, str) and name.strip():
                labels[item["DeviceIdentifier"]] = name.strip()[:128]

    def stores(disk, visited):
        if disk is None or disk in visited or disk not in disks:
            return set(), False
        row = disks[disk]
        if "APFSPhysicalStores" not in row:
            # Shared virtual disks can establish a risk. Distinct virtual disks
            # cannot prove that the underlying physical drives differ.
            return {disk}, disk in hardware
        roots = set()
        known = bool(row["APFSPhysicalStores"])
        for item in row["APFSPhysicalStores"]:
            ids, resolved = stores(_whole(item["DeviceIdentifier"]), visited | {disk})
            roots.update(ids)
            known &= resolved
        return roots, known

    return [(labels.get(name), *stores(_whole(name), set())) for name in names]


def drive_check(devices):
    """Last two entries are destinations. An optional first entry is the source."""
    # st_dev already proves these paths share a volume. A slow diskutil lookup
    # must not change the reviewed plan just because a display label disappeared.
    if len(devices) in (2, 3) and len(set(devices)) == 1:
        return dict(copies="volume", volumes=[None, None],
                    source_shares=[0, 1] if len(devices) == 3 else [])
    volumes = [(None, set(), False) for _ in devices]
    if sys.platform == "darwin":
        try:
            names = _device_names(devices)
            # A newly attached volume can briefly stall diskutil. Re-read both
            # lists together once. Never cache a previous drive relationship.
            try:
                inventory, physical = _inventory(), _inventory("physical")
            except subprocess.TimeoutExpired:
                inventory, physical = _inventory(), _inventory("physical")
            if _device_names(devices) == names:
                volumes = _resolve(names, inventory, physical)
        except (OSError, subprocess.SubprocessError, plistlib.InvalidFileException,
                ValueError, ExpatError, TypeError, AttributeError, KeyError):
            pass  # Offline, slow or unsupported inventory is never a green light.

    def relation(a, b):
        if devices[a] == devices[b]:
            return "volume"
        _, first, one = volumes[a]
        _, second, two = volumes[b]
        if first & second:
            return "shared"
        return "separate" if first and second and one and two else "unknown"

    return dict(copies=relation(-2, -1), volumes=[v[0] for v in volumes[-2:]],
                source_shares=[i for i in range(2) if len(devices) == 3
                               and relation(0, i+1) in ("volume", "shared")])
