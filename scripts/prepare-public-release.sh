#!/usr/bin/env bash
# Clean-room public release prep for Studio—Y Photo.
#
# Default is a dry run: scan the tracked working tree and print what a public
# export would contain. Nothing is written.
#
#   bash scripts/prepare-public-release.sh
#   bash scripts/prepare-public-release.sh --export /tmp/aos-photo-public
#
# --export writes a new git repository with a single orphan commit of the
# tracked HEAD files. Older private history is not copied. Push that
# repository to a public GitHub remote and tag v1.4.0. GitHub Actions then
# builds Studio-Y-Photo-macOS-arm64.dmg and SHA256SUMS.txt from
# .github/workflows/release.yml.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

EXPORT_DIR=""
DRY_RUN=1

usage() {
  cat <<'EOF'
Usage: bash scripts/prepare-public-release.sh [--export TARGET_DIR]

Dry-run by default. Checks that the tracked tree is ready for a public
v1.4.0 Mac release:

  - LICENSE is MIT
  - README.md, CHANGELOG.md, CONTRIBUTING.md, SECURITY.md, and
    .github/workflows/release.yml are present
  - App versions in tauri.conf.json, Cargo.toml, ui/package.json, and
    engine APP_VERSION are 1.4.0
  - No tracked .env, key, certificate, or provisioning files
  - No personal names outside the LICENSE copyright line
  - No private machine home paths

--export TARGET_DIR
  After the checks pass, create TARGET_DIR as a new git repository whose
  only commit is the tracked HEAD tree. TARGET_DIR must not already exist.
EOF
}

fail() {
  echo "prepare-public-release: $*" >&2
  exit 1
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    -h|--help)
      usage
      exit 0
      ;;
    --export)
      [[ $# -ge 2 ]] || fail "--export needs a target directory"
      EXPORT_DIR="$2"
      DRY_RUN=0
      shift 2
      ;;
    --dry-run)
      DRY_RUN=1
      shift
      ;;
    *)
      fail "unknown argument: $1"
      ;;
  esac
done

need_file() {
  local path="$1"
  [[ -f "$ROOT/$path" ]] || fail "missing $path"
}

need_file LICENSE
need_file README.md
need_file CHANGELOG.md
need_file CONTRIBUTING.md
need_file SECURITY.md
need_file .github/workflows/release.yml

if ! grep -q "MIT License" LICENSE; then
  fail "LICENSE is not the MIT license"
fi
if ! grep -q "Permission is hereby granted, free of charge" LICENSE; then
  fail "LICENSE is missing the MIT grant"
fi

python3 - "$ROOT" <<'PY'
import json
import re
import sys
from pathlib import Path

root = Path(sys.argv[1])

def fail(message: str) -> None:
    print(f"prepare-public-release: {message}", file=sys.stderr)
    raise SystemExit(1)

tauri = json.loads((root / "src-tauri" / "tauri.conf.json").read_text(encoding="utf-8"))
if tauri.get("version") != "1.4.0":
    fail(f"tauri.conf.json version is {tauri.get('version')!r}, expected 1.4.0")

cargo = (root / "src-tauri" / "Cargo.toml").read_text(encoding="utf-8")
if not re.search(r'(?m)^version = "1\.4\.0"$', cargo):
    fail("src-tauri/Cargo.toml version is not 1.4.0")

ui = json.loads((root / "ui" / "package.json").read_text(encoding="utf-8"))
if ui.get("version") != "1.4.0":
    fail(f"ui/package.json version is {ui.get('version')!r}, expected 1.4.0")

config = (root / "engine" / "aos_engine" / "config.py").read_text(encoding="utf-8")
if not re.search(r'(?m)^APP_VERSION = "1\.4\.0"$', config):
    fail("engine APP_VERSION is not 1.4.0")
PY

tracked="$(git -C "$ROOT" ls-files)"
[[ -n "$tracked" ]] || fail "git ls-files returned no tracked files"

secret_hits=0
while IFS= read -r path; do
  base="$(basename "$path")"
  case "$base" in
    .env|.env.*|*.pem|*.p12|*.p8|*.key|*.mobileprovision|AuthKey_*.p8)
      echo "tracked secret or signing file: $path" >&2
      secret_hits=$((secret_hits + 1))
      ;;
  esac
  case "$path" in
    *.pem|*.p12|*.p8|*.key|*.mobileprovision|.env|.env.*)
      echo "tracked secret or signing file: $path" >&2
      secret_hits=$((secret_hits + 1))
      ;;
  esac
done <<< "$tracked"
[[ "$secret_hits" -eq 0 ]] || fail "tracked secrets, keys, or certificates are present"

python3 - "$ROOT" <<'PY'
import re
import subprocess
import sys
from pathlib import Path

root = Path(sys.argv[1])
listed = subprocess.check_output(["git", "-C", str(root), "ls-files", "-z"])
paths = [p.decode("utf-8") for p in listed.split(b"\0") if p]

# Personal name belongs on the MIT copyright line only.
personal = re.compile("Eric" + " Yerke")
# Real home directories. /Users/photographer is a unit-test placeholder.
home_users = re.compile(
    r"/Users/(?!photographer(?:/|\"|'|$)|Shared(?:/|\"|'|$)|Guest(?:/|\"|'|$))[A-Za-z0-9._-]+"
)
home_linux = re.compile(r"/home/[A-Za-z0-9._-]+")
win_home = re.compile(r"[A-Za-z]:\\Users\\[^\\]+")

text_suffixes = {
    ".md", ".txt", ".py", ".rs", ".ts", ".tsx", ".js", ".mjs", ".json", ".toml",
    ".yml", ".yaml", ".sh", ".css", ".html", ".svg", ".plist", ".spec",
}

problems: list[str] = []
for rel in paths:
    path = root / rel
    if not path.is_file():
        continue
    suffix = path.suffix.lower()
    name = path.name
    if suffix not in text_suffixes and name not in {"LICENSE", "Makefile", "NOTICE"}:
        continue
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        continue
    if personal.search(text) and rel != "LICENSE":
        problems.append(f"{rel}: personal name")
    if rel == "scripts/prepare-public-release.sh":
        continue
    for match in home_users.finditer(text):
        problems.append(f"{rel}: private machine path {match.group(0)}")
    for match in home_linux.finditer(text):
        if match.group(0) == "/home/user":
            continue
        problems.append(f"{rel}: private machine path {match.group(0)}")
    for match in win_home.finditer(text):
        problems.append(f"{rel}: private machine path {match.group(0)}")

if problems:
    for item in problems:
        print(item, file=sys.stderr)
    print("prepare-public-release: working tree is not clean for a public export", file=sys.stderr)
    raise SystemExit(1)
PY

file_count="$(printf '%s\n' "$tracked" | grep -c . || true)"
echo "public release checks passed"
echo "tracked files: $file_count"
echo "version: 1.4.0"
echo "license: MIT"

if [[ "$DRY_RUN" -eq 1 ]]; then
  echo "dry run: no repository written. Re-run with --export TARGET_DIR to create a single-commit public tree."
  exit 0
fi

[[ -n "$EXPORT_DIR" ]] || fail "--export needs a target directory"
if [[ -e "$EXPORT_DIR" ]]; then
  fail "export target already exists: $EXPORT_DIR"
fi

if [[ -n "$(git status --porcelain --untracked-files=no)" ]]; then
  fail "commit tracked changes before exporting HEAD"
fi
mkdir -p "$EXPORT_DIR"
git -C "$ROOT" archive --format=tar HEAD | tar -x -C "$EXPORT_DIR"

for excluded in RECEIPTS.md engine/tests/test_private_raws.py; do
  [[ ! -e "$EXPORT_DIR/$excluded" ]] || fail "private evidence in public archive"
done

git -C "$EXPORT_DIR" init -b main >/dev/null
git -C "$EXPORT_DIR" add -A
if git -C "$EXPORT_DIR" diff --cached --quiet; then
  fail "export produced an empty tree"
fi

# One orphan commit. Do not copy hooks, remotes, or earlier history.
GIT_AUTHOR_NAME="${GIT_AUTHOR_NAME:-Studio—Y Photo}"
GIT_AUTHOR_EMAIL="${GIT_AUTHOR_EMAIL:-noreply@aos.photo}"
GIT_COMMITTER_NAME="${GIT_COMMITTER_NAME:-Studio—Y Photo}"
GIT_COMMITTER_EMAIL="${GIT_COMMITTER_EMAIL:-noreply@aos.photo}"
export GIT_AUTHOR_NAME GIT_AUTHOR_EMAIL GIT_COMMITTER_NAME GIT_COMMITTER_EMAIL
git -C "$EXPORT_DIR" -c commit.gpgsign=false commit -q -m "$(cat <<'EOF'
Studio—Y Photo 1.4.0

Public source for the local Mac photo editor. Tag v1.4.0 to build
Studio-Y-Photo-macOS-arm64.dmg and SHA256SUMS.txt.
EOF
)"

commits="$(git -C "$EXPORT_DIR" rev-list --count HEAD)"
[[ "$commits" == "1" ]] || fail "export repository has $commits commits, expected 1"
if git -C "$EXPORT_DIR" rev-parse --verify HEAD^ >/dev/null 2>&1; then
  fail "export repository is not an orphan commit"
fi

echo "exported single-commit repository: $EXPORT_DIR"
echo "next: push $EXPORT_DIR to the public GitHub remote and tag v1.4.0"
