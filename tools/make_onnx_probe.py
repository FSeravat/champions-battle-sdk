"""Generate the local ONNX probe fixture and independent reference output."""

import hashlib
from pathlib import Path

import numpy as np
import onnx
from onnx import TensorProto, helper, numpy_helper
from onnx.reference import ReferenceEvaluator


def fixture():
    # Eight signed differences between a pixel and its neighbours.
    filters = np.eye(9, dtype=np.float32)[[0, 1, 2, 3, 5, 6, 7, 8]]
    filters[:, 4] = -1
    weights = (np.arange(24, dtype=np.float32).reshape(8, 3) % 5 - 2) / 4
    graph = helper.make_graph([
        helper.make_node("Conv", ["image", "filters"], ["edges"]),
        helper.make_node("Relu", ["edges"], ["positive"]),
        helper.make_node("MaxPool", ["positive"], ["pooled"], kernel_shape=[2, 2],
                         strides=[2, 2]),
        helper.make_node("GlobalAveragePool", ["pooled"], ["means"]),
        helper.make_node("Flatten", ["means"], ["features"]),
        helper.make_node("Gemm", ["features", "weights"], ["scores"]),
        helper.make_node("Softmax", ["scores"], ["probabilities"], axis=1),
    ], "synthetic-strip",
        [helper.make_tensor_value_info("image", TensorProto.FLOAT, [1, 1, 32, 128])],
        [helper.make_tensor_value_info("probabilities", TensorProto.FLOAT, [1, 3])],
        [numpy_helper.from_array(filters.reshape(8, 1, 3, 3), "filters"),
         numpy_helper.from_array(weights, "weights")])
    model = helper.make_model(graph, opset_imports=[helper.make_opsetid("", 17)], ir_version=9)
    onnx.checker.check_model(model, full_check=True)
    y, x = np.indices((32, 128))
    image = ((x // 4 + y // 8) % 2).astype(np.float32).reshape(1, 1, 32, 128)
    expected, = ReferenceEvaluator(model).run(None, {"image": image})
    return model.SerializeToString(deterministic=True), expected.flatten()


if __name__ == "__main__":
    data, reference = fixture()
    digest = hashlib.sha256(data).hexdigest()
    output = Path("build/ort/fixture.hpp")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        f'constexpr char model_sha256[] = "{digest}";\n'
        f'constexpr unsigned char model[] = {{{", ".join(map(str, data))}}};\n'
        f'constexpr double expected[] = {{{", ".join(map(str, reference.tolist()))}}};\n',
        encoding="ascii")
    print(f"{len(data)} bytes, sha256={digest}, expected={reference}")
