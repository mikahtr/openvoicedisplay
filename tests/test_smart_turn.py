"""Smart Turn without onnxruntime: features, the numpy ONNX runtime, and the model download."""

import hashlib
import os
from pathlib import Path

import numpy as np
import pytest
from homeassistant.core import HomeAssistant
from onnx import TensorProto, helper, numpy_helper
from onnx.reference import ReferenceEvaluator
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.openvoicedisplay import smart_turn
from custom_components.openvoicedisplay.const import DOMAIN, PROJECT_URL
from custom_components.openvoicedisplay.smart_turn import onnx_lite
from custom_components.openvoicedisplay.smart_turn.features import N_SAMPLES, log_mel

RNG = np.random.default_rng(7)


@pytest.mark.parametrize("seconds", [0.3, 2.27, 8.0, 11.0])
def test_features_match_whisper_feature_extractor(seconds):
    from transformers import WhisperFeatureExtractor

    audio = (RNG.standard_normal(int(seconds * 16000)) * 0.1).astype(np.float32)
    clipped = audio[-N_SAMPLES:]
    padded = np.pad(clipped, (N_SAMPLES - len(clipped), 0))  # pipecat pads at the start
    expected = WhisperFeatureExtractor(chunk_length=8)(
        padded,
        sampling_rate=16000,
        return_tensors="np",
        padding="max_length",
        max_length=N_SAMPLES,
        truncation=True,
        do_normalize=True,
    ).input_features[0]
    assert np.abs(log_mel(audio) - expected).max() < 1e-4


def model(nodes, inputs, outputs, weights=()) -> bytes:
    graph = helper.make_graph(
        nodes,
        "g",
        [helper.make_tensor_value_info(n, TensorProto.FLOAT, None) for n in inputs],
        [helper.make_tensor_value_info(n, TensorProto.FLOAT, None) for n in outputs],
        [numpy_helper.from_array(w, name) for name, w in weights],
    )
    return helper.make_model(graph, opset_imports=[helper.make_opsetid("", 18)]).SerializeToString()


def same_as_reference(data: bytes, feeds: dict[str, np.ndarray]) -> None:
    expected = ReferenceEvaluator(data).run(None, feeds)
    got = onnx_lite.run(onnx_lite.load(data), feeds)
    for e, g in zip(expected, got, strict=True):
        np.testing.assert_allclose(g, e, rtol=1e-5, atol=1e-6)


def floats(*shape) -> np.ndarray:
    return RNG.standard_normal(shape).astype(np.float32)


def ints(*values) -> np.ndarray:
    return np.array(values, dtype=np.int64)


def test_attention_like_block_matches_reference():
    """Every operator Smart Turn uses, wired roughly the way its encoder uses them."""
    weights = [
        ("w", floats(4, 3, 3)),
        ("b", floats(4)),
        ("pos", floats(5, 4)),
        ("ln_w", floats(4)),
        ("ln_b", floats(4)),
        ("q", floats(4, 4)),
        ("two", np.array(1.41421, dtype=np.float32)),
        ("one", np.array(1.0, dtype=np.float32)),
        ("half", np.array(0.5, dtype=np.float32)),
        ("heads", ints(1, 5, 2, 2)),
        ("s0", ints(0)),
        ("s1", ints(1)),
        ("axes", ints(1)),
        ("end", ints(9)),
        ("g_w", floats(3, 4)),
        ("g_b", floats(3)),
    ]
    nodes = [
        helper.make_node("Conv", ["x", "w", "b"], ["c"], pads=[1, 1], strides=[2]),
        helper.make_node("Div", ["c", "two"], ["d"]),
        helper.make_node("Erf", ["d"], ["e"]),
        helper.make_node("Add", ["e", "one"], ["e1"]),
        helper.make_node("Mul", ["half", "e1"], ["e2"]),
        helper.make_node("Mul", ["c", "e2"], ["gelu"]),
        helper.make_node("Transpose", ["gelu"], ["t"], perm=[0, 2, 1]),
        helper.make_node("Add", ["t", "pos"], ["h"]),
        helper.make_node("LayerNormalization", ["h", "ln_w", "ln_b"], ["ln"], epsilon=1e-5),
        helper.make_node("MatMul", ["ln", "q"], ["proj"]),
        helper.make_node("Shape", ["proj"], ["shape"], start=0, end=1),
        helper.make_node("Slice", ["heads", "s1", "end"], ["rest"]),
        helper.make_node("Concat", ["shape", "rest"], ["new_shape"], axis=0),
        helper.make_node("Reshape", ["proj", "new_shape"], ["r"], allowzero=1),
        helper.make_node("Softmax", ["r"], ["sm"], axis=-1),
        helper.make_node("Tanh", ["sm"], ["th"]),
        helper.make_node("ReduceSum", ["th", "axes"], ["sum"], keepdims=0),
        helper.make_node("Reshape", ["sum", "flat"], ["f"]),
        helper.make_node("Gemm", ["f", "g_w", "g_b"], ["gm"], transB=1),
        helper.make_node("Sigmoid", ["gm"], ["y"]),
    ]
    weights.append(("flat", ints(1, 4)))
    same_as_reference(model(nodes, ["x"], ["y", "ln"], weights), {"x": floats(1, 3, 10)})


def test_erf_is_accurate():
    import math

    x = np.linspace(-6, 6, 20001, dtype=np.float32)
    expected = np.array([math.erf(float(v)) for v in x])
    assert np.abs(onnx_lite._erf(x) - expected).max() < 1e-6


def test_unknown_operator_is_refused():
    data = model([helper.make_node("Relu", ["x"], ["y"])], ["x"], ["y"])
    with pytest.raises(ValueError, match="Relu"):
        onnx_lite.load(data)


REAL_MODEL = Path(os.environ.get("SMART_TURN_MODEL", "/nonexistent"))


@pytest.mark.skipif(not REAL_MODEL.exists(), reason="set SMART_TURN_MODEL to the downloaded model")
def test_real_model_matches_onnx_reference():
    data = REAL_MODEL.read_bytes()
    features = log_mel((RNG.standard_normal(40000) * 0.05).astype(np.float32))[None]
    same_as_reference(data, {"input_features": features})


@pytest.fixture
def model_file(tmp_path, monkeypatch) -> Path:
    path = tmp_path / "storage" / "model.onnx"
    monkeypatch.setattr(smart_turn, "model_path", lambda hass: path)
    return path


async def test_download_is_verified_and_cached(
    hass: HomeAssistant, aioclient_mock, monkeypatch, model_file
):
    data = model(
        [helper.make_node("Sigmoid", ["input_features"], ["y"])], ["input_features"], ["y"]
    )
    monkeypatch.setattr(smart_turn, "MODEL_SHA256", hashlib.sha256(data).hexdigest())
    aioclient_mock.get(smart_turn.MODEL_URL, content=data)
    assert isinstance(await smart_turn.async_load(hass), smart_turn.SmartTurn)
    assert model_file.read_bytes() == data
    assert aioclient_mock.mock_calls[0][3]["User-Agent"].endswith(f"(+{PROJECT_URL})")
    await smart_turn.async_load(hass)
    assert aioclient_mock.call_count == 1  # second load from disk


async def test_download_with_wrong_checksum_is_refused(
    hass: HomeAssistant, aioclient_mock, model_file
):
    aioclient_mock.get(smart_turn.MODEL_URL, content=b"not the model")
    with pytest.raises(ValueError, match="checksum"):
        await smart_turn.async_load(hass)
    assert not model_file.exists()


async def setup_assistant(hass: HomeAssistant, **options) -> MockConfigEntry:
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    entry = MockConfigEntry(
        domain=DOMAIN, unique_id="assistant", title="Assistant", options=options
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def test_assistant_loads_smart_turn_and_unloads_cleanly(hass: HomeAssistant, monkeypatch):
    from homeassistant.config_entries import ConfigEntryState

    from custom_components.openvoicedisplay.data import assistant_data

    model = object()

    async def fake_load(hass):
        return model

    monkeypatch.setattr(smart_turn, "async_load", fake_load)
    entry = await setup_assistant(hass, smart_turn=True, turn_pause=0.6)
    settings = assistant_data(hass).turn
    assert (settings.model, settings.pause) == (model, 0.6)
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert entry.state is ConfigEntryState.NOT_LOADED
    assert assistant_data(hass) is None


async def test_assistant_without_smart_turn_sets_nothing(hass: HomeAssistant):
    from custom_components.openvoicedisplay.data import assistant_data

    await setup_assistant(hass)
    assert assistant_data(hass).turn is None


async def test_failed_model_load_retries_then_raises_an_issue(hass: HomeAssistant, monkeypatch):
    from homeassistant.helpers import issue_registry as ir

    from custom_components.openvoicedisplay.assistant import smart_turn_module
    from custom_components.openvoicedisplay.data import assistant_data

    calls = []

    async def failing(hass):
        calls.append(1)
        raise OSError("no network")

    monkeypatch.setattr(smart_turn, "async_load", failing)
    monkeypatch.setattr(smart_turn_module, "SMART_TURN_RETRIES", (0, 0))
    await setup_assistant(hass, smart_turn=True)
    await hass.async_block_till_done(wait_background_tasks=True)  # the load runs in the background
    assert len(calls) == 3
    assert assistant_data(hass).turn is None
    assert ir.async_get(hass).async_get_issue("openvoicedisplay", "module_failed_smart_turn")


# --- onnx_lite: operators and refusals on tiny hand-built graphs ------------------------------


def run_graph(data: bytes, feeds: dict[str, np.ndarray]) -> list[np.ndarray]:
    return onnx_lite.run(onnx_lite.load(data), feeds)


def test_gemm_with_transposed_a_and_scaling_matches_reference():
    nodes = [helper.make_node("Gemm", ["a", "b", "c"], ["y"], transA=1, alpha=0.5, beta=2.0)]
    data = model(nodes, ["a", "b"], ["y"], [("c", floats(3))])
    same_as_reference(data, {"a": floats(2, 3), "b": floats(2, 3)})


def test_reduce_sum_without_axes_sums_everything_or_nothing():
    feeds = {"x": floats(2, 3)}
    everything = model([helper.make_node("ReduceSum", ["x"], ["y"], keepdims=0)], ["x"], ["y"])
    same_as_reference(everything, feeds)
    noop = model(
        [helper.make_node("ReduceSum", ["x"], ["y"], noop_with_empty_axes=1)], ["x"], ["y"]
    )
    same_as_reference(noop, feeds)


@pytest.mark.parametrize(
    ("node", "weights", "message"),
    [
        (
            helper.make_node("Conv", ["x", "w"], ["y"], group=2),
            [("w", floats(2, 1, 3))],
            "1-D convolutions",
        ),
        (
            helper.make_node("Conv", ["x", "w"], ["y"], dilations=[2]),
            [("w", floats(2, 2, 3))],
            "1-D convolutions",
        ),
        (
            helper.make_node("Conv", ["x", "w"], ["y"], auto_pad="SAME_UPPER"),
            [("w", floats(2, 2, 3))],
            "auto_pad",
        ),
        (
            helper.make_node("LayerNormalization", ["x", "s"], ["y"], axis=1),
            [("s", floats(4))],
            "last axis",
        ),
    ],
)
def test_unsupported_operator_settings_are_refused(node, weights, message):
    data = model([node], ["x"], ["y"], weights)
    with pytest.raises(ValueError, match=message):
        run_graph(data, {"x": floats(1, 2, 4)})


def test_operator_from_another_domain_is_refused():
    node = helper.make_node("Add", ["x", "x"], ["y"], domain="com.microsoft")
    with pytest.raises(ValueError, match=r"com\.microsoft"):
        onnx_lite.load(model([node], ["x"], ["y"]))


def test_constant_node_is_refused_even_with_a_tensor_attribute():
    node = helper.make_node(
        "Constant", [], ["y"], value=numpy_helper.from_array(floats(2), name="v")
    )
    with pytest.raises(ValueError, match="Constant"):
        onnx_lite.load(model([node], [], ["y"]))


def test_node_attributes_of_every_kind_are_read():
    """Unused string/float-list attributes must not break loading; known ones are applied."""
    node = helper.make_node("Transpose", ["x"], ["y"], perm=[1, 0], note="hi", scales=[1.0, 2.0])
    x = floats(2, 3)
    (y,) = run_graph(model([node], ["x"], ["y"]), {"x": x})
    np.testing.assert_array_equal(y, x.T)


def initializer(tensor) -> bytes:
    graph = helper.make_graph(
        [helper.make_node("Add", ["x", "w"], ["y"])],
        "g",
        [helper.make_tensor_value_info("x", TensorProto.FLOAT, None)],
        [helper.make_tensor_value_info("y", TensorProto.FLOAT, None)],
        [tensor],
    )
    return helper.make_model(graph, opset_imports=[helper.make_opsetid("", 18)]).SerializeToString()


def test_weights_stored_as_typed_lists_not_raw_bytes():
    tensor = helper.make_tensor("w", TensorProto.FLOAT, [3], [1.0, 2.0, 3.0])
    (y,) = run_graph(initializer(tensor), {"x": np.zeros(3, dtype=np.float32)})
    np.testing.assert_array_equal(y, [1.0, 2.0, 3.0])


@pytest.mark.parametrize("kind", [TensorProto.INT64, TensorProto.INT32])
def test_integer_weights_keep_their_values(kind):
    tensor = helper.make_tensor("w", kind, [2], [3, 4])
    graph = onnx_lite.load(initializer(tensor))
    assert graph.weights["w"].tolist() == [3, 4]


def test_double_weights_are_read():
    tensor = numpy_helper.from_array(np.array([0.5, 1.5]), name="w")
    assert onnx_lite.load(initializer(tensor)).weights["w"].tolist() == [0.5, 1.5]


def test_unsupported_weight_type_is_refused():
    tensor = numpy_helper.from_array(np.zeros(2, dtype=np.float16), name="w")
    with pytest.raises(ValueError, match="tensor type"):
        onnx_lite.load(initializer(tensor))


def test_external_weights_are_refused():
    tensor = helper.make_tensor("w", TensorProto.FLOAT, [1], [0.0])
    tensor.data_location = TensorProto.EXTERNAL
    with pytest.raises(ValueError, match="external"):
        onnx_lite.load(initializer(tensor))


def test_unknown_fixed_width_fields_in_the_file_are_skipped():
    data = model([helper.make_node("Sigmoid", ["x"], ["y"])], ["x"], ["y"])
    extra = (
        b"\xf9\x06" + b"\x00" * 8 + b"\xf5\x06" + b"\x00" * 4
    )  # fields 111 (64-bit), 110 (32-bit)
    (y,) = run_graph(extra + data, {"x": np.zeros(1, dtype=np.float32)})
    assert y.tolist() == [0.5]


def test_unsupported_protobuf_wire_type_is_refused():
    data = model([helper.make_node("Sigmoid", ["x"], ["y"])], ["x"], ["y"])
    with pytest.raises(ValueError, match="wire type"):
        onnx_lite.load(b"\x0b" + data)  # field 1, "start group"


# --- SmartTurn.predict -----------------------------------------------------------------------


def test_predict_returns_the_first_model_output_for_the_last_eight_seconds():
    data = model(
        [helper.make_node("Sigmoid", ["input_features"], ["y"])], ["input_features"], ["y"]
    )
    turn = smart_turn.SmartTurn.from_bytes(data)
    pcm = (RNG.standard_normal(20 * 16000) * 3000).astype("<i2").tobytes()
    audio = np.frombuffer(pcm, dtype="<i2")[-N_SAMPLES:].astype(np.float32) / 32768.0
    expected = 1.0 / (1.0 + np.exp(-log_mel(audio).reshape(-1)[0]))
    assert turn.predict(pcm) == pytest.approx(float(expected))
    assert 0.0 < turn.predict(b"\x00\x00" * 1600) < 1.0  # short audio is padded, not rejected
