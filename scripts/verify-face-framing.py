"""Compare face inspection geometry with the actual renderer, using generated coordinates."""

import json
from pathlib import Path
import random
import subprocess
import sys
import tempfile

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "engine"))

from aos_engine.geometry import apply_geometry, normalize_recipe  # noqa: E402


def fixtures():
    rng = random.Random(10)
    sizes = [(170, 111), (129, 164), (175, 175), (239, 101), (180, 120)]
    for index in range(800):
        width, height = sizes[index % len(sizes)]
        recipe = normalize_recipe({
            "aspect": rng.choice(["original", "free", "1:1", "3:2", "2:3", "5:7", "4:5", "16:9"]),
            "crop": {"left": .12, "top": .15, "right": .8, "bottom": .91},
            "portrait": index % 3 == 0,
            "flip_h": index % 2 == 1,
            "flip_v": index % 4 > 1,
            "rotation": rng.choice([0, 90, 180, 270]),
            "angle": rng.choice([0, 1.5, -4, 22, -40, 45, -45, .05, 0]),
            "constrain": rng.choice([True, False]),
        })
        yield width, height, recipe


def editor_projections(cases):
    ui = ROOT / "ui"
    with tempfile.TemporaryDirectory(prefix="face-projection-") as tmp:
        subprocess.run([
            ui / "node_modules/.bin/tsc", "--ignoreConfig", "--types", "node",
            "--module", "nodenext", "--moduleResolution", "nodenext", "--target", "es2022",
            "--outDir", tmp, "--rewriteRelativeImportExtensions", "src/edit/faceFraming.ts",
        ], cwd=ui, check=True)
        Path(tmp, "package.json").write_text('{"type":"module"}')
        program = """
          import {faceProjection} from './edit/faceFraming.js'
          import {readFileSync} from 'node:fs'
          const cases = JSON.parse(readFileSync(0, 'utf8'))
          console.log(JSON.stringify(cases.map(args => faceProjection(...args))))
        """
        result = subprocess.run(
            ["node", "--input-type=module", "-e", program], cwd=tmp,
            input=json.dumps(cases), text=True, stdout=subprocess.PIPE, check=True,
        )
        return json.loads(result.stdout)


def registration_error(width, height, recipe, projection):
    # Encode each pixel center's source position in two channels. The renderer
    # interpolates those coordinates just as it would real photo samples.
    y, x = np.mgrid[:height, :width]
    grid = np.stack([(x + .5) / width, (y + .5) / height, np.ones_like(x)], axis=-1)
    rendered = apply_geometry(grid.astype(np.float32), recipe)
    expected = (projection["height"], projection["width"])
    if rendered.shape[:2] != expected:
        raise AssertionError(f"Frame mismatch {expected} vs {rendered.shape[:2]} at {width} × {height}, {recipe}")

    # Invert the editor's orthogonal transform using the transpose. Omit
    # expansion padding and samples inside the edge interpolation radius.
    a, b, c, d, e, f = projection["matrix"]
    y, x = np.mgrid[:expected[0], :expected[1]]
    dx, dy = x + .5 - e, y + .5 - f
    source_x, source_y = a * dx + b * dy, c * dx + d * dy
    interior = (source_x > 2) & (source_x < width - 2) & (source_y > 2) & (source_y < height - 2)
    errors = np.hypot(source_x - rendered[:, :, 0] * width, source_y - rendered[:, :, 1] * height)
    maximum = float(errors[interior].max())
    if not maximum < .15:
        raise AssertionError(f"Registration error {maximum} px at {width} × {height}, {recipe}")
    return maximum


if __name__ == "__main__":
    cases = list(fixtures())
    results = editor_projections(cases)
    errors = [registration_error(*case, result) for case, result in zip(cases, results, strict=True)]
    print(f"Verified {len(errors)} frames. Maximum interior registration error {max(errors):.4f} source pixels.")
