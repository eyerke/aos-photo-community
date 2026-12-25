"""Stage a relocatable Apple Silicon OpenMP runtime and audit deployment targets."""
import json
import re
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

root = Path(__file__).resolve().parents[1] / "src-tauri"
engine = root / "resources/engine"
internal = engine / "_internal"
target = json.loads((root / "tauri.conf.json").read_text())["bundle"]["macOS"]["minimumSystemVersion"]

# Homebrew libomp targets the host OS, e.g. macOS 26, even on a build for 14.
# Use the redistributable LLVM runtime in the pinned CPython 3.12 arm64 wheel.
with tempfile.TemporaryDirectory() as scratch:
    requirements = Path(scratch) / "runtime.txt"
    requirements.write_text("scikit-learn==1.7.2 --hash=sha256:acbc0f5fd2edd3432a22c69bed78e837c70cf896cd7993d71d51ba6708507476\n")
    subprocess.run([sys.executable, "-m", "pip", "download", "--only-binary=:all:", "--no-deps",
                    "--require-hashes", "--platform", "macosx_12_0_arm64", "-r", str(requirements),
                    "-d", scratch], check=True)
    with zipfile.ZipFile(next(Path(scratch).glob("*.whl"))) as wheel:
        lib = internal / "libomp.dylib"
        lib.unlink(missing_ok=True)
        lib.write_bytes(wheel.read("sklearn/.dylibs/libomp.dylib"))
        lib.chmod(0o755)
        (internal / "OpenMP-LICENSE.txt").write_bytes(wheel.read("scikit_learn-1.7.2.dist-info/licenses/COPYING"))
    subprocess.run(["install_name_tool", "-id", "@rpath/libomp.dylib", str(lib)], check=True)
    subprocess.run(["codesign", "--force", "-s", "-", str(lib)], check=True)


def version(s):
    return tuple(int(n) for n in s.split("."))


files = [engine / "aos-engine"] + [f for f in internal.rglob("*") if f.suffix in {".so", ".dylib"} and not f.is_symlink()]
for i in range(0, len(files), 32):
    output = subprocess.check_output(["otool", "-arch", "arm64", "-l", *files[i:i+32]], text=True)
    for line in output.splitlines():
        if line.endswith(":"):
            current = line[:-1]
        match = re.match(r"\s*minos ([\d.]+)", line)
        if match and version(match[1]) > version(target):
            raise SystemExit(f"{current} requires macOS {match[1]} beyond supported {target}")
print(f"Checked deployment targets for {len(files)} engine binaries")
