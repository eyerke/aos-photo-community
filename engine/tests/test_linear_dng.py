"""Linear DNG files decode, import, and produce a preview without touching the raw."""

from __future__ import annotations

import struct
from pathlib import Path

import numpy as np

from aos_engine.raw_decode import decode_metadata, render_linear
from aos_engine.service import Engine


def write_linear_dng(path: Path, width: int, height: int, orientation: int = 1) -> None:
    yy = np.linspace(0.15, 0.85, height, dtype=np.float32)[:, None]
    xx = np.linspace(0.15, 0.85, width, dtype=np.float32)[None, :]
    rgb = np.dstack(
        [
            np.broadcast_to(xx, (height, width)),
            np.broadcast_to(yy, (height, width)),
            np.full((height, width), 0.45, dtype=np.float32),
        ]
    )
    payload = (np.clip(rgb, 0, 1) * 65535.0 + 0.5).astype("<u2").tobytes()

    entries: list[tuple[int, int, int, object]] = []

    def add_ascii(tag: int, text: str) -> None:
        data = text.encode("ascii") + b"\x00"
        entries.append((tag, 2, len(data), data))

    def add_short(tag: int, values: int | list[int]) -> None:
        seq = [values] if isinstance(values, int) else values
        data = struct.pack("<" + "H" * len(seq), *seq)
        entries.append((tag, 3, len(seq), data if len(seq) > 1 else seq[0]))

    def add_long(tag: int, value: int) -> None:
        entries.append((tag, 4, 1, value))

    def add_bytes(tag: int, data: bytes) -> None:
        entries.append((tag, 1, len(data), data))

    def add_rational(tag: int, pairs: list[tuple[int, int]]) -> None:
        data = b"".join(struct.pack("<II", n, d) for n, d in pairs)
        entries.append((tag, 5, len(pairs), data))

    def add_srational(tag: int, pairs: list[tuple[int, int]]) -> None:
        data = b"".join(struct.pack("<ii", n, d) for n, d in pairs)
        entries.append((tag, 10, len(pairs), data))

    add_long(254, 0)
    add_long(256, width)
    add_long(257, height)
    add_short(258, [16, 16, 16])
    add_short(259, 1)
    add_short(262, 34892)
    add_ascii(271, "AOS")
    add_ascii(272, "Wave6 Linear")
    add_short(274, orientation)
    add_short(277, 3)
    add_long(278, height)
    add_rational(282, [(72, 1)])
    add_rational(283, [(72, 1)])
    add_short(284, 1)
    add_short(296, 2)
    add_bytes(50706, bytes([1, 4, 0, 0]))
    add_bytes(50707, bytes([1, 1, 0, 0]))
    add_ascii(50708, "Wave6 Linear")
    add_short(50714, 0)
    add_long(50717, 65535)
    add_srational(
        50721,
        [
            (4124, 10000),
            (-153, 10000),
            (-82, 10000),
            (-969, 10000),
            (1876, 10000),
            (42, 10000),
            (56, 10000),
            (-204, 10000),
            (1057, 10000),
        ],
    )
    add_rational(50728, [(1, 1), (1, 1), (1, 1)])
    add_short(50778, 21)

    packed: list[tuple[int, int, int, object]] = []
    size_map = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 10: 8}

    def store(tag: int, typ: int, count: int, value: object) -> None:
        nbytes = size_map[typ] * count
        if isinstance(value, int) and nbytes <= 4:
            raw = struct.pack("<H", value) + b"\x00\x00" if typ == 3 else struct.pack("<I", value)
            packed.append((tag, typ, count, raw))
        elif isinstance(value, (bytes, bytearray)) and nbytes <= 4:
            packed.append((tag, typ, count, bytes(value) + b"\x00" * (4 - len(value))))
        else:
            data = value if isinstance(value, (bytes, bytearray)) else struct.pack("<I", int(value))
            packed.append((tag, typ, count, ("OFF", bytes(data))))

    for entry in entries:
        store(*entry)
    store(273, 4, 1, 0)
    store(279, 4, 1, len(payload))
    packed.sort(key=lambda item: item[0])

    ifd_size = 2 + len(packed) * 12 + 4
    extra_offset = 8 + ifd_size
    cursor = extra_offset
    extra = bytearray()
    resolved: list[tuple[int, int, int, bytes]] = []
    for tag, typ, count, raw in packed:
        if isinstance(raw, tuple) and raw[0] == "OFF":
            data = raw[1]
            if cursor % 2:
                extra.append(0)
                cursor += 1
            resolved.append((tag, typ, count, struct.pack("<I", cursor)))
            extra.extend(data)
            cursor += len(data)
        else:
            resolved.append((tag, typ, count, raw if isinstance(raw, (bytes, bytearray)) else b"\x00\x00\x00\x00"))
    if cursor % 2:
        extra.append(0)
        cursor += 1
    image_offset = cursor
    resolved = [(tag, typ, count, struct.pack("<I", image_offset) if tag == 273 else value) for tag, typ, count, value in resolved]

    buf = bytearray(b"II*\x00")
    buf.extend(struct.pack("<I", 8))
    buf.extend(struct.pack("<H", len(resolved)))
    for tag, typ, count, raw in resolved:
        buf.extend(struct.pack("<HHI", tag, typ, count))
        buf.extend(raw[:4].ljust(4, b"\x00"))
    buf.extend(struct.pack("<I", 0))
    buf.extend(extra)
    if len(buf) < image_offset:
        buf.extend(b"\x00" * (image_offset - len(buf)))
    buf.extend(payload)
    path.write_bytes(buf)


def test_linear_dng_metadata_does_not_crash(tmp_path):
    path = tmp_path / "portrait.dng"
    write_linear_dng(path, 80, 120, orientation=1)
    before = path.stat().st_mtime_ns
    info = decode_metadata(path)
    assert info.decode_error is None
    assert info.preview_only is False
    assert info.width == 80
    assert info.height == 120
    linear = render_linear(path, long_side=64)
    assert linear.shape[0] > linear.shape[1]
    assert path.stat().st_mtime_ns == before


def test_linear_dng_exif_orientation_swaps_display_axes(tmp_path):
    path = tmp_path / "turned.dng"
    write_linear_dng(path, 120, 80, orientation=6)
    info = decode_metadata(path)
    assert info.decode_error is None
    assert info.orientation == 6
    assert info.width == 80
    assert info.height == 120
    linear = render_linear(path, long_side=64)
    assert linear.shape[0] > linear.shape[1]


def test_import_linear_dng_writes_preview(data_root, tmp_path):
    folder = tmp_path / "shoot"
    folder.mkdir()
    raw = folder / "pano.dng"
    write_linear_dng(raw, 210, 90, orientation=1)
    before = raw.read_bytes()
    engine = Engine(data_root)
    job = engine.create_job("import", None)
    result = engine.import_folder(str(folder), "wave6", job["id"])
    engine.finish_job(job["id"], result)
    assert result["imported"] == 1
    assert result["skipped"] == []
    frames = engine.list_frames(result["shoot_id"])
    assert len(frames) == 1
    preview = engine.screen_preview(frames[0]["id"])
    assert preview and Path(preview).is_file()
    assert raw.read_bytes() == before
