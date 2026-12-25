"""Per-shoot style offset from a few already-edited frames.

The offset is the mean residual of those frames, shrunk toward 0:

    (k / (k + 5)) * mean(label - prediction)

k = 0 leaves every prediction where the slider head put it. The same
shrink is what kickstart uses when it spreads seed edits across a shoot.
"""

from __future__ import annotations

from collections.abc import Sequence

KAPPA = 5.0


def shrunk_residual_mean(residuals: Sequence[float], *, kappa: float = KAPPA) -> float:
    """Shrink a shoot's mean residual toward 0. An empty reveal shifts nothing."""
    finite = []
    for item in residuals:
        try:
            value = float(item)
        except (TypeError, ValueError):
            continue
        if value == value and value not in {float("inf"), float("-inf")}:
            finite.append(value)
    count = len(finite)
    if count <= 0:
        return 0.0
    raw = float(sum(finite)) / count
    return raw * (count / (count + kappa))


def reveal_count(n_frames: int, k: int) -> int:
    """Frames treated as already edited.

    k = 0 reveals nothing. A shoot with two or more frames keeps at least
    one frame out, so the offset is scored on a frame the editor did not set.
    """
    if k <= 0 or n_frames <= 1:
        return 0
    return min(int(k), n_frames - 1)
