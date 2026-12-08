"""Math Script v2 表达式 → numpy 向量化代码编译器。

把 ms 的 AST 编译成 Python 源码（numpy 表达式），一次 compile 后可对整条
曲线的 x 数组、隐函数的整个网格一次性求值——这是 graph.py 性能的核心。
不支持的构造（表操作、特殊形式等）抛 CodegenUnsupported，调用方回退逐点解释。
"""

import math

from . import ast as A
from .runtime import FuncValue
from .tensor import Tensor

MAX_INLINE_DEPTH = 8


class CodegenUnsupported(Exception):
    pass


# 数学函数 → numpy 同名实现
NP_FUNCS = {
    "sin", "cos", "tan", "asin", "acos", "atan", "sinh", "cosh", "tanh",
    "exp", "sqrt", "floor", "ceil", "log", "log10", "abs",
}
NP_ALIAS = {"ln": "log", "abs": "abs"}
NUMPY = None


def _np():
    global NUMPY
    if NUMPY is None:
        import numpy
        NUMPY = numpy
    return NUMPY


def build_globals():
    np = _np()
    np.seterr(all="ignore")
    g = {"__builtins__": {}, "np": np, "pi": math.pi, "e": math.e,
         "nan": float("nan"), "inf": float("inf")}
    for name in NP_FUNCS:
        g[name] = getattr(np, NP_ALIAS.get(name, name))
    g["sign"] = np.sign
    g["round"] = np.round

    def _elemwise_reduce(fn):
        def wrap(*a):
            arrs = [np.asarray(x) for x in a]
            out = arrs[0]
            for other in arrs[1:]:
                out = fn(out, other)
            return out
        return wrap
    g["min"] = _elemwise_reduce(np.minimum)
    g["max"] = _elemwise_reduce(np.maximum)
    return g


def compile_expr(node, env, varnames):
    """返回 (compiled_code, free_names)。varnames 是表达式参数（x/y 等）。"""
    src = _src(node, {}, env, 0)
    free = _free_names(node, set(varnames), env)
    code = compile(src, "<mts-graph>", "eval")
    return code, free


def _free_names(node, base, env, depth=0):
    found = set()

    def visit(n):
        if n is None or depth > 20:
            return
        if isinstance(n, A.Num) or isinstance(n, A.Str):
            return
        if isinstance(n, A.Name):
            if n.id not in base and n.id not in env.builtins:
                found.add(n.id)
        elif isinstance(n, A.Unary):
            visit(n.operand)
        elif isinstance(n, A.Binary):
            visit(n.left); visit(n.right)
        elif isinstance(n, A.Compare):
            visit(n.left); visit(n.right)
        elif isinstance(n, A.Logic):
            visit(n.left); visit(n.right)
        elif isinstance(n, A.Call):
            if isinstance(n.callee, A.Name) and n.callee.id in env.builtins:
                pass
            elif isinstance(n.callee, A.Name) and n.callee.id in env.cells:
                fv = cell_get_value(env, n.callee.id)
                if isinstance(fv, FuncValue):
                    for a in n.args:
                        visit(a)
                    for b in _walk(fv.body):
                        visit(b)
                else:
                    visit(n.callee)
                    for a in n.args:
                        visit(a)
            else:
                visit(n.callee)
                for a in n.args:
                    visit(a)
        elif isinstance(n, A.Piecewise):
            for b in n.branches:
                visit(b.cond); visit(b.expr)
            visit(n.else_expr)
        # 其余节点类型在 codegen 中不支持，无需收集

    visit(node)
    return found


def _walk(node):
    from . import ast as A2
    # 轻量递归遍历
    if node is None:
        return
    yield node
    for attr in ("operand", "left", "right", "obj", "idx", "inner",
                 "start", "end", "cond", "expr", "else_expr", "callee"):
        child = getattr(node, attr, None)
        if child is not None and isinstance(child, A2.Node):
            yield from _walk(child)
    for attr in ("args", "elements", "branches", "exprs"):
        for child in getattr(node, attr, None) or []:
            yield from _walk(child)


def _src(node, renames, env, depth):
    if depth > MAX_INLINE_DEPTH:
        raise CodegenUnsupported("inline too deep")
    t = type(node)
    if t is A.Num:
        return repr(float(node.value))
    if t is A.Name:
        if node.id in renames:
            return renames[node.id]
        if node.id in env.builtins and isinstance(env.builtins[node.id], (int, float)):
            return repr(float(env.builtins[node.id]))
        return node.id
    if t is A.Unary:
        return f"(-{_src(node.operand, renames, env, depth + 1)})"
    if t is A.Binary:
        l = _src(node.left, renames, env, depth + 1)
        r = _src(node.right, renames, env, depth + 1)
        op = "**" if node.op == "^" else node.op
        return f"({l} {op} {r})"
    if t is A.Compare:
        l = _src(node.left, renames, env, depth + 1)
        r = _src(node.right, renames, env, depth + 1)
        return f"({l} {node.op} {r})"
    if t is A.Logic:
        l = _src(node.left, renames, env, depth + 1)
        if node.op == "not":
            return f"np.logical_not({l})"
        r = _src(node.right, renames, env, depth + 1)
        fn = "np.logical_and" if node.op == "and" else "np.logical_or"
        return f"{fn}({l}, {r})"
    if t is A.Piecewise:
        # np.where 链；无 else 分支 → nan
        acc = _src(node.else_expr, renames, env, depth + 1) if node.else_expr else "nan"
        for b in reversed(node.branches):
            c = _src(b.cond, renames, env, depth + 1)
            v = _src(b.expr, renames, env, depth + 1)
            acc = f"np.where({c}, {v}, {acc})"
        return acc
    if t is A.Call:
        callee = node.callee
        if isinstance(callee, A.Name):
            name = callee.id
            if name in NP_FUNCS or name in NP_ALIAS or name in ("sign", "round", "min", "max"):
                args = ", ".join(_src(a, renames, env, depth + 1) for a in node.args)
                return f"{NP_ALIAS.get(name, name)}({args})"
            if name in env.cells:
                fv = cell_get_value(env, name)
                if isinstance(fv, FuncValue) and len(fv.params) == len(node.args):
                    inner = dict(renames)
                    for p, a in zip(fv.params, node.args):
                        inner[p] = _src(a, renames, env, depth + 1)
                    return _src(fv.body, inner, env, depth + 1)
        raise CodegenUnsupported(f"call {callee}")
    raise CodegenUnsupported(t.__name__)


def cell_get_value(env, name):
    from .runtime import cell_get
    cell = env.cells.get(name)
    return cell_get(env, cell) if cell is not None else None
