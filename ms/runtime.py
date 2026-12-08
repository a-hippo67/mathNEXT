"""Math Script v2 响应式运行时：Cell、依赖图、动态表传播。"""

import math

from . import ast as A
from .errors import MSError
from .tensor import (
    DynTensor, Tensor, as_num, fmt, t_add, t_div, t_get, t_mul, t_set,
    t_sub, locate,
)

SPECIAL_FORMS = {"sum", "int", "dif", "lim"}
RANGE_TYPES = ("RangeVal",)


class RangeVal:
    __slots__ = ("start", "end")

    def __init__(self, start, end):
        self.start = start
        self.end = end

    def ints(self):
        a, b = int(math.ceil(self.start)), int(math.floor(self.end))
        return list(range(a, b + 1))

    def __repr__(self):
        return f"{fmt(self.start)}..{fmt(self.end)}"


class Undefined:
    def __init__(self, reason="undefined"):
        self.reason = reason

    def __repr__(self):
        return f"undefined({self.reason})"


def is_undef(v):
    return isinstance(v, Undefined)


class Cell:
    def __init__(self, name, expr=None, deps=None, kind="value"):
        self.name = name
        self.expr = expr
        self.deps = set(deps or ())
        self.watchers = set()
        self.value = Undefined("not evaluated")
        self.dirty = True
        self.version = 0
        self.kind = kind

    def __repr__(self):
        return f"<Cell {self.name} deps={sorted(self.deps)} v{self.version}>"


class Env:
    def __init__(self):
        self.cells = {}
        self.order = []
        self.router = None          # make_builtins 内注入 EventRouter
        self.builtins = make_builtins(self)
        self.windows = []

    # ---------- 声明 ----------
    def execute(self, program):
        for stmt in program.statements:
            self.declare(stmt)
        return self

    def declare(self, stmt):
        if isinstance(stmt, A.Bind):
            deps = self.deps_of(stmt.expr)
            self._check(deps, stmt)
            self._put(stmt.name, stmt.expr, deps, "value")
            # 表绑定立即求值并冻结：阻断语义从声明时刻生效
            cell = self.cells[stmt.name]
            value = cell_get(self, cell)
            if isinstance(value, Tensor):
                cell.frozen = True
        elif isinstance(stmt, A.FuncDef):
            deps = self.deps_of(stmt.expr, exclude=set(stmt.params))
            self._check(deps, stmt)
            self._put(stmt.name, stmt.expr, deps, "func")
            cell = self.cells[stmt.name]
            cell.value = FuncValue(stmt.name, list(stmt.params), stmt.expr, self)
            cell.dirty = False
        elif isinstance(stmt, A.ExprStmt):
            self.eval(stmt.expr)

    def _check(self, deps, stmt):
        for d in sorted(deps):
            if d not in self.cells and d not in self.builtins:
                raise MSError("E_FORWARD_REF", f"{d} 尚未声明", stmt.line, stmt.col)

    def _put(self, name, expr, deps, kind):
        if name in self.cells:
            cell = self.cells[name]
            for d in cell.deps - deps:
                if d in self.cells:
                    self.cells[d].watchers.discard(name)
            cell.expr = expr
            cell.deps = set(deps)
            cell.kind = kind
            cell.value = Undefined("not evaluated")
            cell.dirty = True
        else:
            cell = Cell(name, expr, deps, kind)
            self.cells[name] = cell
            self.order.append(name)
        for d in deps:
            if d in self.cells:
                self.cells[d].watchers.add(name)
        self.mark_dirty(name, force=True)  # 显式声明穿透冻结

    def deps_of(self, node, exclude=frozenset()):
        found = set()

        def visit(n, loc):
            if n is None:
                return
            if isinstance(n, A.Name):
                if n.id not in loc and n.id not in self.builtins:
                    found.add(n.id)
            elif isinstance(n, A.Unary):
                visit(n.operand, loc)
            elif isinstance(n, (A.Binary, A.Compare)):
                visit(n.left, loc)
                visit(n.right, loc)
            elif isinstance(n, A.Logic):
                visit(n.left, loc)
                visit(n.right, loc)
            elif isinstance(n, A.Call):
                if isinstance(n.callee, A.Name) and n.callee.id in SPECIAL_FORMS:
                    # sum(e, i, r): 第 2 个参数是循环变量
                    loc = loc | {n.args[1].id} if len(n.args) > 1 else loc
                    for a in n.args:
                        visit(a, loc)
                else:
                    visit(n.callee, loc)
                    for a in n.args:
                        visit(a, loc)
                    for a in n.kwargs.values():
                        visit(a, loc)
            elif isinstance(n, A.Attr):
                visit(n.obj, loc)
            elif isinstance(n, A.Index):
                visit(n.obj, loc)
                visit(n.idx, loc)
            elif isinstance(n, A.TableLit):
                for e in n.elements:
                    visit(e, loc)
            elif isinstance(n, A.DynTable):
                visit(n.inner, loc)
            elif isinstance(n, A.RangeExpr):
                visit(n.start, loc)
                visit(n.end, loc)
            elif isinstance(n, A.Piecewise):
                for b in n.branches:
                    visit(b.cond, loc)
                    visit(b.expr, loc)
                visit(n.else_expr, loc)
            elif isinstance(n, A.ExprStmt):
                visit(n.expr, loc)

        visit(node, set(exclude))
        return found

    def mark_dirty(self, name, force=False):
        self._mark(name, set(), force)

    def _mark(self, name, seen, force=False):
        cell = self.cells.get(name)
        if cell is None or name in seen:
            return
        if getattr(cell, "frozen", False) and not force:
            return  # 表冻结：不随响应传播，只随显式重绑定重算
        seen.add(name)
        cell.dirty = True
        for w in cell.watchers:
            self._mark(w, seen)

    # ---------- 求值 ----------
    def get(self, name):
        cell = self.cells.get(name)
        if cell is None:
            raise MSError("E_FORWARD_REF", f"未声明的名字 {name}")
        return cell_get(self, cell)

    def eval(self, node, local=None):
        if node is None:
            return Undefined("empty")
        local = local if local is not None else {}
        t = type(node)

        if t is A.Num:
            return node.value
        if t is A.Str:
            return node.value
        if t is A.Name:
            return self._lookup(node.id, local, node)
        if t is A.Unary:
            v = self.eval(node.operand, local)
            if is_undef(v):
                return v
            n = as_num(v)
            return -n if node.op == "-" else +n
        if t is A.Binary:
            return self._binary(node, local)
        if t is A.Compare:
            l, r = self.eval(node.left, local), self.eval(node.right, local)
            if is_undef(l) or is_undef(r):
                return False
            if node.op == "in":
                return _contains(r, l)
            try:
                return {"==": l == r, "!=": l != r, "<": l < r,
                        "<=": l <= r, ">": l > r, ">=": l >= r}[node.op]
            except TypeError:
                return False
        if t is A.Logic:
            if node.op == "not":
                return not truthy(self.eval(node.left, local))
            if node.op == "and":
                return truthy(self.eval(node.left, local)) and truthy(self.eval(node.right, local))
            return truthy(self.eval(node.left, local)) or truthy(self.eval(node.right, local))
        if t is A.Call:
            return self._call(node, local)
        if t is A.Attr:
            return self._attr(node, local)
        if t is A.Index:
            obj = self.eval(node.obj, local)
            idx = self.eval(node.idx, local)
            if isinstance(obj, (Tensor, DynTensor)):
                return t_get(obj, idx)
            raise MSError("E_TYPE", "只能对表使用下标", node.line, node.col)
        if t is A.TableLit:
            return table_from_nested([self.eval(e, local) for e in node.elements])
        if t is A.DynTable:
            inner = self.eval(node.inner, local)
            if isinstance(inner, Tensor):
                if isinstance(inner, DynTensor):
                    return inner
                return DynTensor(list(inner.data), inner.shape,
                                 propagate=(node.mode == "live"))
            raise MSError("E_TYPE", "dyn/live 只能作用于表", node.line, node.col)
        if t is A.RangeExpr:
            return RangeVal(as_num(self.eval(node.start, local)),
                            as_num(self.eval(node.end, local)))
        if t is A.Piecewise:
            for b in node.branches:
                if truthy(self.eval(b.cond, local)):
                    return self.eval(b.expr, local)
            if node.else_expr is not None:
                return self.eval(node.else_expr, local)
            return Undefined("no branch matched")
        if t is A.ExprStmt:
            return self.eval(node.expr, local)
        raise MSError("E_TYPE", f"无法求值 {t.__name__}", node.line, node.col)

    def _lookup(self, name, local, node):
        if name in local:
            return local[name]
        if name in self.builtins:
            return self.builtins[name]
        if name in self.cells:
            return cell_get(self, self.cells[name])
        raise MSError("E_FORWARD_REF", f"{name} 尚未声明", node.line, node.col)

    def _binary(self, node, local):
        op = node.op
        l = self.eval(node.left, local)
        if op == "^":
            r = self.eval(node.right, local)
            if is_undef(l) or is_undef(r):
                return Undefined("pow")
            return as_num(l) ** as_num(r)
        r = self.eval(node.right, local)
        if is_undef(l):
            return l
        if is_undef(r):
            return r
        try:
            if op == "+":
                return t_add(l, r)
            if op == "-":
                return t_sub(l, r)
            if op == "*":
                return t_mul(l, r)
            if op == "/":
                return t_div(l, r)
            if op == "%":
                return as_num(l) % as_num(r) if as_num(r) != 0 else math.nan
        except MSError:
            raise
        except (TypeError, ZeroDivisionError) as e:
            return Undefined(f"{op}: {e}")
        raise MSError("E_TYPE", f"未知运算符 {op}", node.line, node.col)

    def _call(self, node, local):
        callee = node.callee
        # 特殊形式：传原始 AST
        if isinstance(callee, A.Name) and callee.id in SPECIAL_FORMS:
            fn = self.builtins[callee.id].fn
            try:
                return fn(self, node.args, local)
            except MSError:
                raise
            except Exception as e:
                return Undefined(f"{callee.id}: {e}")
        fv = self.eval(callee, local)
        args = [self.eval(a, local) for a in node.args]
        kwargs = {k: self.eval(v, local) for k, v in node.kwargs.items()}
        if isinstance(fv, BuiltinFunc):
            try:
                return fv.fn(*args, **kwargs)
            except MSError:
                raise
            except TypeError as e:
                raise MSError("E_ARITY", f"{fv.name}: {e}", node.line, node.col)
            except Exception as e:
                return Undefined(f"{fv.name}: {e}")
        if isinstance(fv, FuncValue):
            if len(args) != len(fv.params):
                raise MSError("E_ARITY",
                              f"{fv.name} 需要 {len(fv.params)} 个参数，得到 {len(args)}",
                              node.line, node.col)
            return fv.env.eval(fv.body, dict(zip(fv.params, args)))
        if isinstance(fv, BoundMethod):
            try:
                return fv.fn(*args, **kwargs)
            except MSError:
                raise
            except TypeError as e:
                raise MSError("E_ARITY", f"{fv.name}: {e}", node.line, node.col)
        if isinstance(fv, Undefined):
            return fv
        raise MSError("E_TYPE", f"不可调用: {type(fv).__name__}", node.line, node.col)

    def _attr(self, node, local):
        obj = self.eval(node.obj, local)
        if isinstance(obj, dict):
            if node.name in obj:
                return obj[node.name]
            raise MSError("E_EVENT", f"未知属性 .{node.name}", node.line, node.col)
        if isinstance(obj, FuncValue):
            if node.name == "bond":
                return BoundMethod(f"bond:{obj.name}",
                                   lambda *a: obj.bond(obj, self, *a))
            raise MSError("E_TYPE", f"函数没有方法 .{node.name}", node.line, node.col)
        if hasattr(obj, "_ms_attr"):
            fn = obj._ms_attr(node.name)
            if fn is not None:
                return BoundMethod(f"{type(obj).__name__}.{node.name}", fn)
        raise MSError("E_TYPE", f"{type(obj).__name__} 没有属性 .{node.name}",
                      node.line, node.col)

    def snapshot(self):
        return {n: cell_get(self, self.cells[n]) for n in self.order}


class BuiltinFunc:
    def __init__(self, name, fn):
        self.name = name
        self.fn = fn

    def __repr__(self):
        return f"<builtin {self.name}>"


class BoundMethod:
    def __init__(self, name, fn):
        self.name = name
        self.fn = fn


class FuncValue:
    def __init__(self, name, params, body, env):
        self.name = name
        self.params = list(params)
        self.body = body
        self.env = env

    def bond(self, self_func, env, event):
        if not isinstance(event, str):
            raise MSError("E_EVENT", "bond 参数必须是事件名（如 mouse.left.unpress）")
        if env.router is None:
            raise MSError("E_EVENT", "没有可用的窗口系统")
        env.router.bond(event, self_func)
        return f"bonded {self_func.name} -> {event}"

    def __repr__(self):
        return f"<func {self.name}({', '.join(self.params)})>"


def cell_get(env, cell):
    frozen = getattr(cell, "frozen", False)
    need = cell.dirty
    if not need and not frozen:
        for d, stamp in getattr(cell, "dep_stamps", {}).items():
            dep_cell = env.cells.get(d)
            if dep_cell is not None and _dep_stamp(env, dep_cell) != stamp:
                need = True
                break
    if not need:
        return cell.value
    cell.dirty = False
    try:
        if cell.expr is None:
            value = cell.value
        else:
            value = env.eval(cell.expr)
    except MSError as e:
        value = Undefined(e.message)
    cell.value = value
    cell.version += 1
    cell.dep_stamps = {d: _dep_stamp(env, env.cells[d])
                       for d in cell.deps if d in env.cells}
    if isinstance(value, Tensor):
        cell.frozen = True  # 表绑定只求值一次，重绑定才重算
    return value


def _dep_stamp(env, dep_cell):
    v = cell_get(env, dep_cell)
    tv = v.version if isinstance(v, DynTensor) and v.propagate else 0
    return (dep_cell.version, tv)


def truthy(v):
    if is_undef(v):
        return False
    if isinstance(v, Tensor):
        return bool(v.value()) if v.is_scalar() else False
    return bool(v)


def _contains(container, item):
    v = as_num(item)
    if isinstance(container, Tensor):
        if container.dim == 1 and len(container.data) == 2:
            lo, hi = sorted(container.data)  # 两元素表 → 区间判断（与 v1 一致）
            return lo <= v <= hi
        return any(x == v for x in container.data)
    if isinstance(container, RangeVal):
        return container.start <= v <= container.end
    return False


def table_from_nested(nested):
    """把嵌套 list/数 构造为 Tensor；元素必须是数。"""
    shape = _shape_of(nested)
    flat = []

    def collect(x):
        if isinstance(x, Tensor):
            if x.is_scalar():
                flat.append(x.data[0])
            else:
                for e in x.data:
                    flat.append(e)
            return
        if isinstance(x, list):
            for e in x:
                collect(e)
            return
        if isinstance(x, bool):
            flat.append(float(x))
            return
        if isinstance(x, (int, float)):
            flat.append(float(x))
            return
        raise MSError("E_TYPE", f"表元素必须是数，得到 {type(x).__name__}")

    collect(nested)
    return Tensor(flat, shape)


def _shape_of(x, depth=0):
    if isinstance(x, Tensor):
        return x.shape
    if isinstance(x, list):
        if not x:
            return (0,)
        subs = {_shape_of(e, depth + 1) for e in x}
        if len(subs) > 1:
            raise MSError("E_TYPE", "表各行线度不一致")
        return (len(x),) + subs.pop()
    return ()


# ---------- 内置 ----------

def make_builtins(env):
    import math as m

    b = {
        "pi": m.pi, "π": m.pi, "e": m.e,
        "on": "on", "off": "off", "auto": "auto", "manual": "manual",
        "rect": "rect", "polar": "polar",
        "true": True, "false": False,
    }
    for name in ("sin", "cos", "tan", "asin", "acos", "atan",
                 "sinh", "cosh", "tanh", "exp", "sqrt", "floor", "ceil"):
        fn = getattr(m, name)
        b[name] = BuiltinFunc(name, lambda v, f=fn: f(as_num(v)))
    b["ln"] = BuiltinFunc("ln", lambda v: m.log(as_num(v)) if as_num(v) > 0 else m.nan)
    b["log10"] = BuiltinFunc("log10", lambda v: m.log10(as_num(v)) if as_num(v) > 0 else m.nan)
    b["abs"] = BuiltinFunc("abs", lambda v: abs(as_num(v)))
    b["sign"] = BuiltinFunc("sign", lambda v: (as_num(v) > 0) - (as_num(v) < 0))
    b["round"] = BuiltinFunc("round", lambda v, n=0: round(as_num(v), int(n)))
    b["min"] = BuiltinFunc("min", lambda *a: min(as_num(x) for x in a))
    b["max"] = BuiltinFunc("max", lambda *a: max(as_num(x) for x in a))
    b["nan"] = m.nan

    def _bi_set(t, idx, v):
        # 动态/活态表原地修改。活态表的 version 变化会通过依赖戳自动传播下游。
        return t_set(t, idx, v)

    b["size"] = BuiltinFunc("size", _bi_size)
    b["locate"] = BuiltinFunc("locate", _bi_locate)
    b["get"] = BuiltinFunc("get", _bi_get)
    b["set"] = BuiltinFunc("set", _bi_set)
    b["make"] = BuiltinFunc("make", _bi_make)
    b["range"] = BuiltinFunc("range", lambda a, b_: [float(x) for x in range(int(a), int(b_) + 1)])
    b["fmt"] = BuiltinFunc("fmt", lambda v: fmt(v))
    b["type_of"] = BuiltinFunc("type_of", _bi_type_of)

    # 特殊形式（raw AST）
    b["sum"] = BuiltinFunc("sum", _sp_sum)
    b["int"] = BuiltinFunc("int", _sp_int)
    b["dif"] = BuiltinFunc("dif", _sp_dif)
    b["lim"] = BuiltinFunc("lim", _sp_lim)

    # 图形与事件命名空间
    from .graph import graph_ns, mouse_ns, key_ns, EventRouter
    b["graph"] = graph_ns(env)
    b["mouse"] = mouse_ns()
    b["key"] = key_ns()
    env.router = EventRouter(env)
    return b


def _bi_size(t):
    if isinstance(t, (Tensor, DynTensor)):
        return Tensor([float(s) for s in t.shape], (t.dim,))
    raise MSError("E_TYPE", "size 的参数必须是表")


def _bi_locate(t, v):
    if isinstance(t, (Tensor, DynTensor)):
        return locate(t, v)
    raise MSError("E_TYPE", "locate 的第一个参数必须是表")


def _bi_get(t, idx):
    return t_get(t, idx)


def _bi_make(*args):
    if not args:
        raise MSError("E_ARITY", "make 需要至少一个维度参数")
    *dims, v = args
    shape = tuple(int(as_num(d)) for d in dims)
    return Tensor.full(shape, float(as_num(v)))


def _bi_type_of(v):
    if isinstance(v, DynTensor):
        return "dyn_table"
    if isinstance(v, Tensor):
        return "table" if v.dim > 0 else "number"
    if isinstance(v, bool):
        return "bool"
    if isinstance(v, (int, float)):
        return "number"
    if isinstance(v, str):
        return "string"
    if isinstance(v, FuncValue):
        return "func"
    return type(v).__name__


# ---------- 特殊形式 ----------

def _sp_sum(env, args, local):
    if len(args) != 3:
        raise MSError("E_ARITY", "sum(e(i), i, a..b) 需要 3 个参数")
    expr_node, var_node, rng_node = args
    if not isinstance(var_node, A.Name):
        raise MSError("E_PARSE", "sum 的第二个参数必须是变量名")
    var = var_node.id
    rng = env.eval(rng_node, local)
    total = 0.0
    for item in _iterate(env, rng):
        loc = dict(local)
        loc[var] = item
        v = env.eval(expr_node, loc)
        if not is_undef(v):
            total += as_num(v)
    return total


def _iterate(env, rng):
    if isinstance(rng, RangeVal):
        return [float(i) for i in rng.ints()]
    if isinstance(rng, Tensor):
        if rng.dim == 1:
            return list(rng.data)
        raise MSError("E_TYPE", "sum 的第三个参数需为范围或一维表")
    raise MSError("E_TYPE", "sum 的第三个参数需为 a..b 或表")


def _sp_int(env, args, local):
    if len(args) != 4:
        raise MSError("E_ARITY", "int(f, x, a, b) 需要 4 个参数")
    f = env.eval(args[0], local)
    if not isinstance(args[1], A.Name):
        raise MSError("E_PARSE", "int 的第二个参数必须是变量名")
    var = args[1].id
    a = as_num(env.eval(args[2], local))
    b = as_num(env.eval(args[3], local))
    if b < a:
        a, b = b, a
    if b == a:
        return 0.0
    n = 400
    h = (b - a) / n
    total = _call1(env, f, var, a, local) + _call1(env, f, var, b, local)
    for k in range(1, n):
        total += (4 if k % 2 else 2) * _call1(env, f, var, a + k * h, local)
    return total * h / 3.0


def _sp_dif(env, args, local):
    if len(args) != 3:
        raise MSError("E_ARITY", "dif(f, x, a) 需要 3 个参数")
    f = env.eval(args[0], local)
    if not isinstance(args[1], A.Name):
        raise MSError("E_PARSE", "dif 的第二个参数必须是变量名")
    var = args[1].id
    a = as_num(env.eval(args[2], local))
    h = 1e-5
    return (_call1(env, f, var, a + h, local) - _call1(env, f, var, a - h, local)) / (2 * h)


def _sp_lim(env, args, local):
    if len(args) != 3:
        raise MSError("E_ARITY", "lim(f, x, a) 需要 3 个参数")
    f = env.eval(args[0], local)
    if not isinstance(args[1], A.Name):
        raise MSError("E_PARSE", "lim 的第二个参数必须是变量名")
    var = args[1].id
    a = as_num(env.eval(args[2], local))
    left = _approach(env, f, var, a, -1, local)
    right = _approach(env, f, var, a, +1, local)
    if left is None or right is None:
        return m_nan()
    if abs(left - right) < 1e-6 * max(1.0, abs(left), abs(right)):
        return (left + right) / 2
    return m_nan()


def m_nan():
    import math
    return math.nan


def _approach(env, f, var, a, side, local):
    vals = []
    for k in range(1, 9):
        h = 10.0 ** (-k)
        v = _call1(env, f, var, a + side * h, local)
        if is_undef(v) or v != v:
            continue
        vals.append(as_num(v))
    if len(vals) < 3:
        return None
    # 收敛判断：最后两级差异足够小
    if abs(vals[-1] - vals[-2]) < 1e-6 * max(1.0, abs(vals[-1])):
        return vals[-1]
    return None


def _call1(env, f, var, x, local):
    """调用函数值或表达式：绑定一个参数。"""
    if isinstance(f, FuncValue):
        if len(f.params) != 1:
            raise MSError("E_ARITY", f"{f.name} 需要 1 个参数")
        return f.env.eval(f.body, {f.params[0]: x})
    if isinstance(f, BuiltinFunc):
        return f.fn(x)
    raise MSError("E_TYPE", "int/dif/lim 的第一个参数必须是函数")
