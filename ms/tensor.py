"""Math Script v2 表（n 维张量）。零维表即数；数在实现里就是 Python 数，表是 Tensor。

同维表运算：各维线度扩展至最大，缺位补 0。不同维表运算报 E_DIM。
"""

import math

from .errors import MSError

DIM_ERR = ("E_DIM", "不同维度的表无法运算")


class Tensor:
    __slots__ = ("data", "shape")

    def __init__(self, data, shape):
        self.data = list(data)
        self.shape = tuple(shape)
        expect = 1
        for s in self.shape:
            expect *= s
        if expect != len(self.data):
            raise MSError("E_TYPE", f"表形状 {self.shape} 与元素数 {len(self.data)} 不符")

    @classmethod
    def scalar(cls, v):
        return cls([v], ())

    @classmethod
    def full(cls, shape, v):
        n = 1
        for s in shape:
            n *= s
        return cls([v] * n, tuple(shape))

    @property
    def dim(self):
        return len(self.shape)

    def is_scalar(self):
        return self.dim == 0

    def value(self):
        """零维表的数值。"""
        if not self.is_scalar():
            raise MSError("E_TYPE", "期望一个数（零维表），得到表 " + str(self.shape))
        return self.data[0]

    def strides(self):
        st, acc = [], 1
        for s in reversed(self.shape):
            st.insert(0, acc)
            acc *= s
        return tuple(st)

    def flat_index(self, idx):
        if len(idx) != self.dim:
            raise MSError("E_INDEX", f"索引维数 {len(idx)} 与表维数 {self.dim} 不符")
        flat = 0
        for i, s, st in zip(idx, self.shape, self.strides()):
            if not (0 <= i < s):
                raise MSError("E_INDEX", f"索引 {i} 越界（该维线度 {s}）")
            flat += i * st
        return flat

    def unravel(self, flat):
        idx = []
        rem = flat
        for s in reversed(self.shape):
            idx.insert(0, rem % s)
            rem //= s
        return idx

    def __repr__(self):
        return "Tensor" + str(self.to_nested())

    def to_nested(self):
        return _nested(self.data, self.shape)


def _nested(data, shape):
    if not shape:
        return data[0]
    if len(shape) == 1:
        return list(data)
    step = len(data) // shape[0]
    return [_nested(data[i * step:(i + 1) * step], shape[1:]) for i in range(shape[0])]


def fmt(v):
    if isinstance(v, Tensor):
        return str(v.to_nested())
    if isinstance(v, float):
        if v != v:
            return "nan"
        if v == math.inf:
            return "∞"
        if v == -math.inf:
            return "-∞"
        if v.is_integer() and abs(v) < 1e15:
            return str(int(v))
        return f"{v:.10g}"
    if isinstance(v, str):
        return f'"{v}"'
    return str(v)


def as_num(v):
    if isinstance(v, Tensor):
        return v.value()
    if isinstance(v, (int, float)):
        return v
    raise MSError("E_TYPE", f"期望数，得到 {type(v).__name__}")


def _extend(shape_a, shape_b):
    """同维线度扩展至最大。返回统一 shape。"""
    return tuple(max(a, b) for a, b in zip(shape_a, shape_b))


def _padded(t, shape):
    """把表数据按新 shape 重排，缺位补 0（低维对齐原点）。"""
    out = [0.0] * int(math.prod(shape))
    if not t.data:
        return Tensor(out, shape)
    st_new = []
    acc = 1
    for s in reversed(shape):
        st_new.insert(0, acc)
        acc *= s
    for fi, idx in enumerate(_iter_indices(t.shape)):
        if all(idx[k] < shape[k] for k in range(len(shape))):
            out[sum(i * s for i, s in zip(idx, st_new))] = t.data[fi]
    return Tensor(out, shape)


def _iter_indices(shape):
    if not shape:
        yield ()
        return
    total = int(math.prod(shape))
    for f in range(total):
        idx = []
        rem = f
        for s in reversed(shape):
            idx.insert(0, rem % s)
            rem //= s
        yield tuple(idx)


def _elementwise(a, b, op):
    a_t = a if isinstance(a, Tensor) else None
    b_t = b if isinstance(b, Tensor) else None
    # 数 op 数 → 数（保持裸数，不包 Tensor）
    if a_t is None and b_t is None:
        return op(float(a), float(b))
    # 数 op 表 → 广播
    if a_t is None:
        return Tensor([op(float(a), x) for x in b_t.data], b_t.shape)
    if b_t is None:
        return Tensor([op(x, float(b)) for x in a_t.data], a_t.shape)
    # 表 op 表：维度数不同 → E_DIM；同维数线度不同 → 扩展补 0
    if a_t.dim != b_t.dim:
        raise MSError(DIM_ERR[0], DIM_ERR[1],
                      detail=f"左 {a_t.shape} vs 右 {b_t.shape}")
    shape = _extend(a_t.shape, b_t.shape)
    pa, pb = _padded(a_t, shape), _padded(b_t, shape)
    return Tensor([op(x, y) for x, y in zip(pa.data, pb.data)], shape)


def t_add(a, b):
    return _elementwise(a, b, lambda x, y: x + y)


def t_sub(a, b):
    return _elementwise(a, b, lambda x, y: x - y)


def t_mul(a, b):
    return _elementwise(a, b, lambda x, y: x * y)


def t_div(a, b):
    def div(x, y):
        return math.nan if y == 0 else x / y
    return _elementwise(a, b, div)


def locate(t, v):
    """数 v 在表的哪一格：一维表索引，线度 = 原表维度；未找到返回空表。"""
    target = as_num(v)
    for fi, x in enumerate(t.data):
        if x == target:
            return Tensor([float(i) for i in t.unravel(fi)], (t.dim,))
    return Tensor([], (0,))


def t_get(t, idx_table):
    if isinstance(idx_table, Tensor):
        idx = [int(x) for x in idx_table.data]
    elif isinstance(idx_table, (int, float)):
        idx = [int(idx_table)]
    else:
        raise MSError("E_INDEX", "索引必须是一维表或数")
    return t.data[t.flat_index(idx)]


def t_set(t, idx_table, v):
    if not isinstance(t, DynTensor):
        raise MSError("E_TYPE", "set 只能修改动态表（dyn）")
    idx = [int(x) for x in idx_table.data] if isinstance(idx_table, Tensor) else [int(idx_table)]
    val = as_num(v)
    t.data[t.flat_index(idx)] = val
    t.bump()
    return val


class DynTensor(Tensor):
    """可变表。propagate=False 为动态表（内容可变但阻断下游传播），
    propagate=True 为活态表（可变且自动传播，依赖戳随 version 变化）。"""

    def __init__(self, data, shape, propagate=False):
        super().__init__(data, shape)
        self.version = 0
        self.propagate = propagate

    def bump(self):
        self.version += 1


def make_table(shape, v=0.0):
    return Tensor.full(shape, float(v))
