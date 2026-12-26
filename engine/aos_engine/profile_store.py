"""Local personal profiles. Only the small selection file changes at activation."""
import json
import os
import tempfile
from pathlib import Path

SLOTS = ("personal-style-a", "personal-style-b", "personal-style-c")
LEGACY = "personal-style"


def read(root: Path) -> dict:
    path = root / "models" / "active-profile.json"
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(state, dict):
            raise ValueError
    except (OSError, ValueError):
        state = {}
    latest = state.get("personal")
    previous = state.get("previous")
    if latest not in SLOTS:
        latest = LEGACY
    if previous not in (*SLOTS, LEGACY) or previous == latest:
        previous = None
    source = state.get("source")
    return {"personal": latest, "previous": previous,
            "source": source if source in ("personal", "previous", "shipped") else None}


def save(root: Path, state: dict) -> None:
    folder = root / "models"
    folder.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=folder, delete=False) as stream:
        path = Path(stream.name)
        try:
            stream.write(json.dumps(state).encode())
            stream.flush()
            os.fsync(stream.fileno())
            stream.close()
            path.replace(folder / "active-profile.json")
        finally:
            path.unlink(missing_ok=True)
