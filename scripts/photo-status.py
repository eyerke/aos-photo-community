"""Read local AOS Photo status. Optionally verify an installed Mac Shortcut."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time

HELPER = Path(__file__).with_name("shortcut-status.sh")
TASKS = {"import", "edit", "cull", "export", "relink"}
STATES = {"unknown", "interrupted", "unfinished", "incomplete", "cancelled", "running", "error", "done"}


def decode(data):
    if len(data) > 1024:
        raise ValueError
    row = json.loads(data)
    if not isinstance(row, dict):
        raise ValueError
    if set(row) == {"status"} and row["status"] in ("no_library", "no_jobs", "unavailable"):
        return row
    if set(row) == {"task", "status", "percent", "updated_at"}:
        updated = row.pop("updated_at")
        if type(updated) is not int or updated <= 0:
            raise ValueError
        row["age_seconds"] = int(time.time()) - updated
    if (set(row) != {"task", "status", "percent", "age_seconds"}
            or row["task"] not in TASKS or row["status"] not in STATES
            or type(row["percent"]) is not int or not 0 <= row["percent"] <= 100
            or type(row["age_seconds"]) is not int or row["age_seconds"] < 0):
        raise ValueError
    return row


def read_status():
    try:
        raw = subprocess.check_output(["/bin/sh", HELPER], timeout=3, stdin=subprocess.DEVNULL,
                                      stderr=subprocess.DEVNULL)
        return decode(raw)
    except (OSError, subprocess.SubprocessError, TypeError, ValueError, RecursionError):
        return {"status": "unavailable"}


def installed(identifier, timeout):
    # A private, fresh path prevents a previous success from surviving a timeout.
    with tempfile.TemporaryDirectory(prefix="aos-status-") as tmp:
        path = Path(tmp) / "status.txt"
        subprocess.run(["/usr/bin/shortcuts", "run", identifier, "--output-type", "public.plain-text",
                        "--output-path", path], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, check=True, timeout=timeout)
        with path.open("rb") as stream:
            return decode(stream.read(1025))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check-installed", metavar="ID", help="Run a trusted AOS Photo status Shortcut by UUID")
    parser.add_argument("--timeout", type=int, default=5, choices=range(1, 31), metavar="1-30")
    args = parser.parse_args(argv)
    issue = None
    if args.check_installed is not None:
        import uuid
        try:
            identifier = str(uuid.UUID(args.check_installed)).upper()
        except ValueError:
            parser.error("Use the UUID from shortcuts list --show-identifiers.")
        start = time.monotonic()
        try:
            native = installed(identifier, args.timeout)
        except subprocess.TimeoutExpired:
            issue = "Shortcuts timed out. Stop the pending run. Try Get File from Folder with Automation/Status.json."
        except (OSError, subprocess.SubprocessError, TypeError, ValueError, RecursionError):
            issue = "Shortcuts returned no valid status. Check the installed action and its permissions."
    local = read_status()
    print(json.dumps(local, separators=(",", ":")))
    if local["status"] == "unavailable":
        print("Local status unavailable.", file=sys.stderr)
        return 1
    if args.check_installed is not None and not issue:
        elapsed = time.monotonic() - start
        if (any(native.get(k) != local.get(k) for k in ("status", "task", "percent"))
                or abs(native.get("age_seconds", 0) - local.get("age_seconds", 0)) > elapsed + 1):
            issue = "Shortcut and catalog disagree. Recheck after the job settles."
    if issue:
        print(issue, "Showing local status only.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
