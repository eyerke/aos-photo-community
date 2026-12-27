"""Exercise cleanup without mounting or ejecting a real disk."""
from pathlib import Path
import runpy
import subprocess
from unittest.mock import patch

import pytest


detach = runpy.run_path(str(Path(__file__).resolve().parents[2] / "scripts/verify-mac-rebuild.py"))["detach"]


@pytest.mark.parametrize("errors", [
    [""],
    ["hdiutil: couldn't eject disk - Resource busy", "resource busy", ""],
    ["Permission denied"],
    ["Resource busy"] * 6,
])
def test_detach_only_retries_busy_images(tmp_path, errors):
    cmd = ["hdiutil", "detach", tmp_path]
    results = [subprocess.CompletedProcess(cmd, int(bool(msg)), stderr=msg) for msg in errors]
    with patch("subprocess.run", side_effect=results) as run, patch("time.sleep") as sleep:
        if errors[-1]:
            with pytest.raises(subprocess.CalledProcessError):
                detach(tmp_path)
        else:
            detach(tmp_path)
    assert [call.args[0] for call in run.call_args_list] == [cmd] * len(errors)
    assert sleep.call_count == len(errors) - 1
    assert sum(call.args[0] for call in sleep.call_args_list) <= 8


@pytest.mark.parametrize("remaining", [True, False])
def test_detach_busy_after_mount_point_disappears(tmp_path, remaining):
    import plistlib

    image = tmp_path / "Primary.sparseimage"
    mount = tmp_path / "First"
    images = [{"image-path": "/other", "system-entities": [{"dev-entry": "/dev/disk1"}]}]
    if remaining:
        images.append({"image-path": str(image), "system-entities": [{"dev-entry": "/dev/disk6"}]})
    results = [subprocess.CompletedProcess([], 1, stderr="Resource busy"),
               subprocess.CompletedProcess([], 0)]
    with patch("subprocess.check_output", return_value=plistlib.dumps({"images": images})), \
            patch("subprocess.run", side_effect=results) as run, patch("time.sleep"):
        detach(mount, image)
    assert [call.args[0][-1] for call in run.call_args_list] == [mount] + (["/dev/disk6"] if remaining else [])


media_scratch = runpy.run_path(str(Path(__file__).resolve().parents[2] / "scripts/verify-mac-rebuild.py"))["media_scratch"]


def test_scratch_cleanup_leaves_unrelated_media(tmp_path):
    original = tmp_path / "Existing.ARW"
    original.write_bytes(b"leave this photo alone")
    with pytest.raises(ValueError, match="interrupted"):
        with media_scratch(tmp_path) as scratch:
            (scratch / "Event").mkdir()
            (scratch / "Event" / "Public.ARW").write_bytes(b"public fixture")
            raise ValueError("interrupted")
    assert list(tmp_path.iterdir()) == [original]
    assert original.read_bytes() == b"leave this photo alone"


def test_scratch_cleanup_refuses_directory_substitution(tmp_path):
    with pytest.raises(RuntimeError, match="different folder"):
        with media_scratch(tmp_path) as scratch:
            scratch.rename(tmp_path / "moved")
            scratch.mkdir()
            (scratch / "Existing.ARW").write_bytes(b"existing")
    assert (scratch / "Existing.ARW").read_bytes() == b"existing"


@pytest.mark.parametrize("filename, error, ignored", [
    ("._Event", FileNotFoundError, True),
    ("._Public.ARW", FileNotFoundError, True),
    ("Public.ARW", FileNotFoundError, False),
    ("._Public.ARW", PermissionError, False),
])
def test_scratch_cleanup_only_ignores_vanished_appledouble(tmp_path, filename, error, ignored):
    def paired_unlink(folder, *, onerror):
        onerror(None, folder / filename, (error, error(), None))
        folder.rmdir()

    with patch("shutil.rmtree", side_effect=paired_unlink):
        if ignored:
            with media_scratch(tmp_path):
                pass
        else:
            with pytest.raises(error):
                with media_scratch(tmp_path):
                    pass
