import subprocess
from unittest.mock import patch

import pytest

from aos_photo import backup, backup_drives as drives


def disk(name, *stores):
    result = {"DeviceIdentifier": name}
    if stores:
        result["APFSPhysicalStores"] = [{"DeviceIdentifier": dev} for dev in stores]
    return result


def inventory(*disks):
    return {"AllDisksAndPartitions": list(disks)}


@pytest.fixture
def probe(monkeypatch):
    mac = disk("disk3", "disk0s2")
    mac["APFSVolumes"] = [{"DeviceIdentifier": "disk3s1", "VolumeName": " Primary "}]
    volumes = inventory(disk("disk0"), mac, disk("disk6", "disk10s1"), disk("disk10"),
                        disk("disk11", "disk0s1", "disk10s2"), disk("disk4"), disk("disk5", "disk4s1"),
                        disk("disk12", "disk12s1"), disk("disk13", "disk14s1", "disk0s3"))
    physical = inventory(disk("disk0"), disk("disk10"))
    monkeypatch.setattr(drives, "_inventory", lambda *args: physical if args else volumes)
    monkeypatch.setattr(drives, "_device_names", lambda devices: list(devices))
    with patch.object(drives.sys, "platform", "darwin"):
        yield drives.drive_check


def test_distinguishes_card_from_copy_relationships(probe):
    assert probe(["disk3s1", "disk3s1", "disk10s1"]) == {
        "copies": "separate", "volumes": ["Primary", None], "source_shares": [0]}
    assert probe(["disk3s1", "disk3s2", "disk3s2"])["copies"] == "volume"
    assert probe(["disk3s1", "disk6s1", "disk0s3"])["source_shares"] == [1]
    assert probe(["disk0s2", "disk10s1"])["source_shares"] == []


@pytest.mark.parametrize("a,b,status", [
    ("disk3s1", "disk3s2", "shared"),      # sibling APFS volumes
    ("disk3s1s1", "disk0s3", "shared"),   # snapshot, another partition
    ("disk6s1", "disk10s3", "shared"),
    ("disk3s1", "disk6s1", "separate"),
    ("disk11s1", "disk6s1", "shared"),     # multi-store container
    ("disk11s1", "disk0s2", "shared"),
    ("disk4s1", "disk5s2", "shared"),      # virtual disk, known overlap
    ("disk3s1", "disk5s1", "unknown"),     # virtual backing unknown
    ("disk12s1", "disk0s1", "unknown"),    # cycle
    ("disk13s1", "disk10s1", "unknown"),   # missing member
    ("disk13s1", "disk0s2", "shared"),
    ("network", "disk3s2", "unknown"),
])
def test_apfs_and_virtual_storage(probe, a, b, status):
    assert probe([a, b])["copies"] == status


def test_changed_mapping_during_probe_is_inconclusive(probe, monkeypatch):
    values = iter([["disk3s1", "disk10s1"], ["disk3s1", None]])
    monkeypatch.setattr(drives, "_device_names", lambda _: next(values))
    assert probe([1, 2])["copies"] == "unknown"


@pytest.mark.parametrize("error", [OSError(), subprocess.TimeoutExpired("diskutil", .8), ValueError()])
def test_failed_inventory_keeps_volume_warning(probe, monkeypatch, error):
    def failed(*args):
        raise error
    monkeypatch.setattr(drives, "_inventory", failed)
    assert probe([1, 2])["copies"] == "unknown"
    assert probe([1, 1])["copies"] == "volume"


def test_single_volume_plans_need_no_disk_inventory(probe, monkeypatch, tmp_path):
    def unexpected(*args):
        pytest.fail("The filesystem already confirmed the shared volume")

    monkeypatch.setattr(drives, "_inventory", unexpected)
    assert probe([1, 1]) == {"copies": "volume", "volumes": [None, None], "source_shares": []}
    source, a, b = [tmp_path / name for name in ("Source", "A", "B")]
    for folder in (source, a, b):
        folder.mkdir()
    photo = source / "source.jpg"
    photo.write_bytes(b"test")
    args = str(source), [str(a), str(b)]
    reviewed = backup.plan(*args)[0]
    assert reviewed["drive_check"] == {"copies": "volume", "volumes": [None, None], "source_shares": [0, 1]}
    assert backup.plan(*args)[0]["token"] == reviewed["token"]
    photo.write_bytes(b"updated")
    assert backup.plan(*args)[0]["token"] != reviewed["token"]


def test_plan_requires_new_review_if_drive_relationship_changes(tmp_path, monkeypatch):
    source, a, b = [tmp_path / name for name in ("Source", "A", "B")]
    for folder in (source, a, b):
        folder.mkdir()
    (source / "source.jpg").write_bytes(b"test")
    body = {"source": str(source), "destinations": [str(a), str(b)]}
    monkeypatch.setattr(backup, "drive_check", lambda _: {"copies": "separate"})
    reviewed = backup.plan(**body)[0]
    monkeypatch.setattr(backup, "drive_check", lambda _: {"copies": "shared"})
    assert backup.plan(**body)[0]["token"] != reviewed["token"]


@pytest.mark.parametrize("slow_call", [(), ("physical",)])
def test_one_inventory_timeout_preserves_reviewed_drive_check(probe, monkeypatch, slow_call):
    devices = ["disk3s1", "disk10s1"]
    reviewed = probe(devices)
    original = drives._inventory
    calls = []

    def transient(*args):
        calls.append(args)
        if args == slow_call and calls.count(args) == 1:
            raise subprocess.TimeoutExpired("diskutil", .8)
        return original(*args)

    monkeypatch.setattr(drives, "_inventory", transient)
    assert probe(devices) == reviewed
    assert calls.count(slow_call) == 2


def test_inventory_retry_does_not_accept_a_remapped_device(probe, monkeypatch):
    devices = ["disk3s1", "disk10s1"]
    names = iter([devices, ["disk3s1", "disk3s2"]])
    monkeypatch.setattr(drives, "_device_names", lambda _: next(names))
    original = drives._inventory
    calls = []

    def transient(*args):
        calls.append(args)
        if len(calls) == 1:
            raise subprocess.TimeoutExpired("diskutil", .8)
        return original(*args)

    monkeypatch.setattr(drives, "_inventory", transient)
    assert probe(devices)["copies"] == "unknown"
    assert calls == [(), (), ("physical",)]
