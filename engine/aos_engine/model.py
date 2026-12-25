"""Style-model interface and the built-in ONNX residual head.

The interface is what the edit pipeline calls. ONNX Runtime (CPU EP on Linux,
CoreML EP on Apple Silicon when the session is created there) runs the head.
The shipped head is a Gemm: it moves a neutral frame from the EY base preset
toward the §6.3 target medians, and it raises exposure when the frame is dark.
It is not trained on the photographer's catalogs. See GAPS.md.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np

from aos_engine.features import FEATURE_NAMES

RESIDUAL_KEYS = [
    "Exposure2012",
    "Contrast2012",
    "Highlights2012",
    "Shadows2012",
    "Whites2012",
    "Blacks2012",
    "Vibrance",
    "Saturation",
    "delta_mired",
    "delta_tint",
]

N_IN = len(FEATURE_NAMES)
N_OUT = len(RESIDUAL_KEYS)


class StyleModel:
    """Model interface. Implementations return one residual per RESIDUAL_KEYS entry."""

    version = "interface"

    def predict(self, features: np.ndarray) -> np.ndarray:
        raise NotImplementedError


class OnnxStyleModel(StyleModel):
    def __init__(self, path: Path):
        import onnxruntime as ort

        self.path = Path(path)
        self.session = ort.InferenceSession(str(self.path), providers=["CPUExecutionProvider"])
        self.version = "ey-residual-1.0.0"
        self.provider = self.session.get_providers()[0]

    def predict(self, features: np.ndarray) -> np.ndarray:
        matrix = np.asarray(features, dtype=np.float32).reshape(1, N_IN)
        out = self.session.run(["residuals"], {"features": matrix})[0]
        return np.asarray(out, dtype=np.float32).reshape(N_OUT)


def model_path() -> Path:
    return Path(__file__).resolve().parent / "models" / "ey_residual.onnx"


def build_onnx(path: Path | None = None) -> Path:
    """Write the stand-in Gemm head. Weights are intentional, not trained."""
    import onnx
    from onnx import TensorProto, helper, numpy_helper

    path = Path(path or model_path())
    path.parent.mkdir(parents=True, exist_ok=True)
    weight = np.zeros((N_IN, N_OUT), dtype=np.float32)
    # mean luma (feature 0): darker frames get a larger exposure residual.
    weight[0, 0] = -0.85
    # highlight clip pulls exposure back down.
    weight[4, 0] = -0.55
    # crushed shadows ask for a little more exposure.
    weight[5, 0] = 0.25
    # flat frames get a bit more contrast residual.
    weight[15, 1] = 6.0
    # Bias is the EY target median minus the base preset (§6.3 − §5.2):
    # exposure 0.85-0.40, contrast 52-27, highlights 0, shadows 39-29.
    bias = np.array(
        [0.45, 25.0, 0.0, 10.0, 0.0, 0.0, 0.0, 0.0, -8.0, 2.0],
        dtype=np.float32,
    )
    x = helper.make_tensor_value_info("features", TensorProto.FLOAT, [1, N_IN])
    y = helper.make_tensor_value_info("residuals", TensorProto.FLOAT, [1, N_OUT])
    node = helper.make_node("Gemm", ["features", "W", "b"], ["residuals"])
    graph = helper.make_graph(
        [node],
        "ey_residual",
        [x],
        [y],
        [numpy_helper.from_array(weight, "W"), numpy_helper.from_array(bias, "b")],
    )
    model = helper.make_model(graph, opset_imports=[helper.make_opsetid("", 13)])
    model.ir_version = 8
    onnx.checker.check_model(model)
    onnx.save(model, path)
    return path


def load_model() -> OnnxStyleModel:
    path = model_path()
    if not path.exists():
        build_onnx(path)
    return OnnxStyleModel(path)


if __name__ == "__main__":
    print(build_onnx())
