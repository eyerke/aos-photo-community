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
