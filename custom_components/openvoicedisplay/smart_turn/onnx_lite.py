"""Run a small ONNX model with numpy alone.

onnxruntime has no wheels for Home Assistant's Alpine (musl) image, so this reads the ONNX
protobuf directly and executes the graph node by node. It covers exactly the operators the
Smart Turn v3 model uses; anything else raises, so a new model version cannot run half-supported.
"""

import struct
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

_DTYPES = {1: np.float32, 6: np.int32, 7: np.int64, 9: np.bool_, 11: np.float64}


def _fields(buf: bytes):
    """Yield (field number, wire type, value) of one protobuf message."""
    pos, end = 0, len(buf)
    value: int | bytes
    while pos < end:
        key, pos = _varint(buf, pos)
        number, wire = key >> 3, key & 7
        if wire == 0:
            value, pos = _varint(buf, pos)
        elif wire == 1:
            value, pos = buf[pos : pos + 8], pos + 8
        elif wire == 2:
            size, pos = _varint(buf, pos)
            value, pos = buf[pos : pos + size], pos + size
        elif wire == 5:
            value, pos = buf[pos : pos + 4], pos + 4
        else:
            raise ValueError(f"unsupported protobuf wire type {wire}")
        yield number, wire, value


def _varint(buf: bytes, pos: int) -> tuple[int, int]:
    result = shift = 0
    while True:
        byte = buf[pos]
        pos += 1
        result |= (byte & 0x7F) << shift
        if byte < 0x80:
            return result, pos
        shift += 7


def _signed(value: int) -> int:
    return value - (1 << 64) if value >= 1 << 63 else value


def _ints(wire: int, value: Any) -> list[int]:
    """A repeated int64 field: packed (bytes) or a single varint."""
    if wire == 0:
        return [_signed(value)]
    out, pos = [], 0
    while pos < len(value):
        number, pos = _varint(value, pos)
        out.append(_signed(number))
    return out


def _tensor(buf: bytes) -> tuple[str, np.ndarray]:
    dims: list[int] = []
    dtype, name, raw = 1, "", None
    floats: list[float] = []
    ints: list[int] = []
    for number, wire, value in _fields(buf):
        if number == 1:
            dims += _ints(wire, value)
        elif number == 2:
            dtype = value
        elif number == 4:
            floats += (
                list(struct.unpack(f"<{len(value) // 4}f", value))
                if wire == 2
                else [struct.unpack("<f", value)[0]]
            )
        elif number in (5, 7):
            ints += _ints(wire, value)
        elif number == 8:
            name = value.decode()
        elif number == 9:
            raw = value
        elif number == 14 and value == 1:
            raise ValueError("external tensor data is not supported")
    np_type = _DTYPES.get(dtype)
    if np_type is None:
        raise ValueError(f"unsupported tensor type {dtype}")
    if raw is not None:
        array = np.frombuffer(raw, dtype=np.dtype(np_type).newbyteorder("<")).copy()
    else:
        array = np.array(floats if np_type in (np.float32, np.float64) else ints, dtype=np_type)
    return name, array.reshape(dims)


def _attribute(buf: bytes) -> tuple[str, Any]:
    name, value_out = "", None
    ints: list[int] = []
    floats: list[float] = []
    for number, wire, value in _fields(buf):
        if number == 1:
            name = value.decode()
        elif number == 2:
            value_out = struct.unpack("<f", value)[0]
        elif number == 3:
            value_out = _signed(value)
        elif number == 4:
            value_out = value
        elif number == 5:
            value_out = _tensor(value)[1]
        elif number == 7:
            floats += (
                list(struct.unpack(f"<{len(value) // 4}f", value))
                if wire == 2
                else [struct.unpack("<f", value)[0]]
            )
        elif number == 8:
            ints += _ints(wire, value)
    if value_out is None:
        value_out = ints or floats
    return name, value_out


@dataclass
class Node:
    op: str
    inputs: list[str]
    outputs: list[str]
    attrs: dict[str, Any] = field(default_factory=dict)


@dataclass
class Graph:
    nodes: list[Node]
    weights: dict[str, np.ndarray]
    inputs: list[str]
    outputs: list[str]
    # per node: intermediate values not needed after it (keeps one call at ~13 MB, not ~155 MB)
    release: list[list[str]] = field(default_factory=list)


def _value_name(buf: bytes) -> str:
    return next(v.decode() for n, _, v in _fields(buf) if n == 1)


def load(model: bytes) -> Graph:
    """Parse an ONNX ModelProto (opset 18 or similar, default domain only)."""
    graph = next(v for n, _, v in _fields(model) if n == 7)
    nodes, weights, inputs, outputs = [], {}, [], []
    for number, _, value in _fields(graph):
        if number == 1:
            node = Node("", [], [])
            for n, _, v in _fields(value):
                if n == 1:
                    node.inputs.append(v.decode())
                elif n == 2:
                    node.outputs.append(v.decode())
                elif n == 4:
                    node.op = v.decode()
                elif n == 5:
                    key, attr = _attribute(v)
                    node.attrs[key] = attr
                elif n == 7 and v:
                    raise ValueError(f"unsupported operator domain {v.decode()}")
            if node.op not in _OPS:
                raise ValueError(f"unsupported operator {node.op}")
            nodes.append(node)
        elif number == 5:
            name, array = _tensor(value)
            weights[name] = array
        elif number == 11:
            inputs.append(_value_name(value))
        elif number == 12:
            outputs.append(_value_name(value))
    last_use: dict[str, int] = {}
    for index, node in enumerate(nodes):
        for name in node.inputs:
            last_use[name] = index
    release: list[list[str]] = [[] for _ in nodes]
    for name, index in last_use.items():
        if name and name not in weights and name not in outputs:
            release[index].append(name)
    return Graph(nodes, weights, [i for i in inputs if i not in weights], outputs, release)


def run(graph: Graph, feeds: dict[str, np.ndarray]) -> list[np.ndarray]:
    values = {**graph.weights, **feeds}
    for node, done in zip(graph.nodes, graph.release, strict=True):
        args = [values[name] if name else None for name in node.inputs]
        result = _OPS[node.op](args, node.attrs)
        results = result if isinstance(result, tuple) else (result,)
        for name, value in zip(node.outputs, results, strict=True):
            values[name] = value
        for name in done:
            del values[name]
    return [values[name] for name in graph.outputs]


# --- operators ------------------------------------------------------------------------------


def _erf(x: np.ndarray) -> np.ndarray:
    """erf with |error| < 1.5e-7 (Abramowitz & Stegun 7.1.26), in place where possible."""
    z = np.abs(x)
    t = 1.0 / (1.0 + np.float32(0.3275911) * z)
    poly = np.float32(1.061405429) * t
    for coefficient in (-1.453152027, 1.421413741, -0.284496736, 0.254829592):
        poly += np.float32(coefficient)
        poly *= t
    np.multiply(z, z, out=z)
    np.negative(z, out=z)
    np.exp(z, out=z)
    poly *= z  # erfc(|x|)
    np.subtract(1.0, poly, out=poly)
    return np.copysign(poly, x, out=poly)


def _conv(args, attrs):
    x, w = args[0], args[1]
    bias = args[2] if len(args) > 2 else None
    if (
        attrs.get("group", 1) != 1
        or x.ndim != 3
        or any(d != 1 for d in attrs.get("dilations", [1]))
    ):
        raise ValueError("only 1-D convolutions without groups/dilation are supported")
    if attrs.get("auto_pad", b"NOTSET") != b"NOTSET":
        raise ValueError("Conv auto_pad is not supported")
    left, right = attrs.get("pads", [0, 0])
    stride = attrs.get("strides", [1])[0]
    out_ch, in_ch, k = w.shape
    padded = np.pad(x, ((0, 0), (0, 0), (left, right)))
    windows = sliding_window_view(padded, k, axis=2)[:, :, ::stride]  # (N, C, L, K)
    cols = windows.transpose(0, 2, 1, 3).reshape(x.shape[0], windows.shape[2], in_ch * k)
    y = cols @ w.reshape(out_ch, in_ch * k).T
    if bias is not None:
        y = y + bias
    return np.ascontiguousarray(y.transpose(0, 2, 1))


def _layer_norm(args, attrs):
    x, scale = args[0], args[1]
    bias = args[2] if len(args) > 2 else None
    axis = attrs.get("axis", -1)
    if axis != -1:
        raise ValueError("LayerNormalization only over the last axis")
    mean = x.mean(axis=-1, keepdims=True)
    var = ((x - mean) ** 2).mean(axis=-1, keepdims=True)
    y = (x - mean) / np.sqrt(var + attrs.get("epsilon", 1e-5)) * scale
    return y + bias if bias is not None else y


def _reshape(args, attrs):
    x, shape = args[0], [int(s) for s in args[1]]
    if not attrs.get("allowzero", 0):
        shape = [x.shape[i] if s == 0 else s for i, s in enumerate(shape)]
    return x.reshape(shape)


def _slice(args, attrs):
    data, starts, ends = args[0], args[1], args[2]
    axes = args[3] if len(args) > 3 and args[3] is not None else range(len(starts))
    steps = args[4] if len(args) > 4 and args[4] is not None else [1] * len(starts)
    index = [slice(None)] * data.ndim
    for start, end, axis, step in zip(starts, ends, axes, steps, strict=True):
        index[int(axis)] = slice(int(start), int(end), int(step))
    return data[tuple(index)]


def _softmax(args, attrs):
    x = args[0]
    axis = attrs.get("axis", -1)
    e = np.exp(x - x.max(axis=axis, keepdims=True))
    return e / e.sum(axis=axis, keepdims=True)


def _reduce_sum(args, attrs):
    x = args[0]
    axes = args[1] if len(args) > 1 and args[1] is not None else None
    if axes is None or len(axes) == 0:
        if attrs.get("noop_with_empty_axes", 0):
            return x
        axes = range(x.ndim)
    return x.sum(axis=tuple(int(a) for a in axes), keepdims=bool(attrs.get("keepdims", 1)))


def _gemm(args, attrs):
    a, b = args[0], args[1]
    if attrs.get("transA", 0):
        a = a.T
    if attrs.get("transB", 0):
        b = b.T
    y = attrs.get("alpha", 1.0) * (a @ b)
    if len(args) > 2 and args[2] is not None:
        y = y + attrs.get("beta", 1.0) * args[2]
    return y


def _shape(args, attrs):
    shape = args[0].shape
    return np.array(shape[attrs.get("start", 0) : attrs.get("end", len(shape))], dtype=np.int64)


_OPS: dict[str, Callable[[list, dict], Any]] = {
    "Add": lambda a, _: a[0] + a[1],
    "Concat": lambda a, at: np.concatenate(a, axis=at["axis"]),
    "Conv": _conv,
    "Div": lambda a, _: a[0] / a[1],
    "Erf": lambda a, _: _erf(a[0]),
    "Gemm": _gemm,
    "LayerNormalization": _layer_norm,
    "MatMul": lambda a, _: np.matmul(a[0], a[1]),
    "Mul": lambda a, _: a[0] * a[1],
    "ReduceSum": _reduce_sum,
    "Reshape": _reshape,
    "Shape": _shape,
    "Sigmoid": lambda a, _: 1.0 / (1.0 + np.exp(-a[0])),
    "Slice": _slice,
    "Softmax": _softmax,
    "Tanh": lambda a, _: np.tanh(a[0]),
    "Transpose": lambda a, at: np.transpose(a[0], at.get("perm")),
}
