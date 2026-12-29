"""Native renderer residuals from paired renders of the *same* sidecar.

The fitted model stays private. Only an 8x3 color finish is embedded, using
the existing renderer and XMP stamp. No effect on Adobe's develop settings.
"""
import numpy as np

from .finish_color import _basis


def _context(frame, settings):
    return np.clip([1., (settings["Temperature"]-5600)/1700, (settings["Tint"]-8)/16,
                    (settings["Exposure2012"]-.55)/1.1, (settings["Contrast2012"]-32)/28,
                    (settings["Shadows2012"]-28)/32, (settings["Highlights2012"]+25)/38,
                    np.log2(max(50., frame.get("iso") or 100)/320.)/3.,
                    float(frame["camera"] == "ILCE-7RM2")], -1.6, 1.6)


def fit(pairs, penalty=.002):
    """Equal weight per shoot, then per frame. Keep a separate share for faces.

    Each tuple contains shoot ID, frame, settings, native RGB, Camera Raw RGB
    and a face mask, sampled on the same registered grid in display sRGB.
    """
    pairs = list(pairs)
    groups = [row[0] for row in pairs]
    if len(set(groups)) < 4 or len(pairs) < 12 or not np.isfinite(penalty) or penalty <= 0:
        raise ValueError("Need matched renders across multiple shoots and positive regularization")
    counts = {key: groups.count(key) for key in set(groups)}
    inputs, targets, masses = [], [], []
    for group, frame, settings, a, b, faces in pairs:
        a, b = np.asarray(a, float), np.asarray(b, float)
        faces = np.asarray(faces, bool)
        if (a.shape != b.shape or a.ndim != 2 or a.shape[1] != 3 or len(a) < 80
                or faces.shape != (len(a),) or not np.all((a >= 0) & (a <= 1))
                or not np.all((b >= 0) & (b <= 1))):
            raise ValueError("Expected corresponding sRGB samples")
        # Eliminate the offset and linear term so neutral black and white stay fixed.
        inputs.append(np.kron(_context(frame, settings), _basis(a)[:, 2:]))
        targets.append(b-a)
        mass = np.full(len(a), 1./len(a))
        if faces.sum() >= 16:
            mass = .8*mass + .2*faces/faces.sum()
        masses.append(mass/counts[group])
    x, y = np.vstack(inputs), np.vstack(targets)
    base = weight = np.concatenate(masses)
    for _ in range(3):
        xt = (x*(weight/weight.sum())[:, None]).T
        weights = np.linalg.solve(xt @ x + penalty*np.eye(x.shape[1]), xt @ y)
        residual = np.linalg.norm(x @ weights-y, axis=1)
        weight = base*np.minimum(1., .045/np.maximum(residual, 1.e-8))
    if not np.isfinite(weights).all():
        raise ValueError("Non-finite rendering fit")
    return dict(version=1, cameras=sorted({r[1]["camera"] for r in pairs}),
                count=len(pairs), weights=weights.reshape(-1, 6, 3).round(8).tolist())


def freeze(model, frame, settings, flash=False):
    """Freeze just this image's response, limiting changes even outside the fit."""
    if model is None or flash or frame.get("camera") not in model.get("cameras", []):
        return None
    x = _context(frame, settings)
    weights = np.asarray(model.get("weights"), float)
    if (model.get("version") != 1 or weights.shape != (len(x), 6, 3)
            or not np.all(np.abs(weights) <= 1) or not np.isfinite(x).all()):
        raise ValueError("Invalid native portrait response")
    result = np.zeros((8, 3))
    result[2:] = np.tensordot(x, weights, axes=1)
    # Evaluate saturated and neutral combinations before exporting the matrix.
    grid = np.indices((5, 5, 5)).reshape(3, -1).T/4.
    peak = np.max(np.abs(_basis(grid) @ result))
    result *= min(1., .072/max(peak, 1.e-8))
    # Under ordinary fill the original response is already close. Allow more
    # correction for deep recovery and artificial light, but back off at
    # extreme tungsten where few matched examples support the transform.
    lift = np.clip((settings["Exposure2012"]-.65)/.5, 0., 1.)
    warm = np.clip((5350.-settings["Temperature"])/800., 0., 1.)
    support = np.clip((settings["Temperature"]-3200.)/650., 0., 1.)
    result *= .10 + .76*max(lift, warm)*support
    return np.clip(result, -.45, .45).round(6).tolist()
