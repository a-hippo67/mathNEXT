"""Math Script v2 图形系统：每个 graph 一个独立 Tkinter 窗口。

性能核心：表达式 AST 编译为 numpy 向量化代码（ms/codegen.py），
普通函数整条曲线一次求值、隐函数整个网格一次求值；
隐函数用 marching squares 提取等值线，只对符号变化的网格单元做插值。
"""

import math
import time
import tkinter as tk

import numpy as np

from .codegen import build_globals, compile_expr, CodegenUnsupported
from .errors import MSError
from .runtime import BuiltinFunc, FuncValue, cell_get, is_undef
from .tensor import Tensor, as_num, fmt

GLOBALS = build_globals()
GLOBALS["__builtins__"] = {}

COLORS = ["#d62728", "#1f77b4", "#2ca02c", "#ff7f0e", "#9467bd", "#17becf"]

DEFAULT_PROPS = {
    "axes": "rect", "ticks": "on", "tick_mode": "auto", "tick_step": 1.0,
    "grid": "on", "grid_mode": "auto", "grid_step": 1.0,
    "xrange": [-10.0, 10.0], "yrange": [-10.0, 10.0],
    "zoom": "on", "auto_fresh": "on",
}
EDIT_KEYS = set(DEFAULT_PROPS)

MOUSE_EVENTS = {"mouse.left.press", "mouse.left.unpress"}
KEY_EVENTS = {f"key.f{k}.{s}" for k in range(1, 13) for s in ("press", "unpress")}
KNOWN_EVENTS = MOUSE_EVENTS | KEY_EVENTS

SAMPLE_N = 900          # 普通函数每条线的采样数
DEFAULT_IMPLICIT_N = 180

_root = None
WINDOWS = []


def _get_root():
    global _root
    if _root is None:
        _root = tk.Tk()
        _root.withdraw()
    return _root


class CompiledFn:
    """编译后的向量化函数：整条曲线 / 整个网格一次求值。"""

    def __init__(self, env, fv):
        self.env = env
        self.fv = fv
        self.vars = list(fv.params)
        self.code, self.free = compile_expr(fv.body, env, set(self.vars))

    def eval_vals(self, **vals):
        loc = {}
        for k in self.vars:
            loc[k] = vals[k]
        for name in self.free:
            cell = self.env.cells.get(name)
            loc[name] = as_num(cell_get(self.env, cell))
        with np.errstate(all="ignore"):
            return eval(self.code, GLOBALS, loc)


def graph_ns(env):
    return {"new": BuiltinFunc("graph.new", lambda name, **kw: _graph_new(env, name, **kw))}


def _graph_new(env, name, **kw):
    if not isinstance(name, str):
        raise MSError("E_TYPE", "graph.new 的第一个参数必须是图名字符串")
    obj = GraphObj(name, env=env, **{k: v for k, v in kw.items() if k in DEFAULT_PROPS})
    WINDOWS.append(obj)
    return obj


class GraphObj:
    def __init__(self, name, env=None, **props):
        self.env = env
        self.name = name
        self.lines = []          # dict(kind, label, f, deps, compiled, resolution)
        self.props = dict(DEFAULT_PROPS)
        self.view = [list(DEFAULT_PROPS["xrange"]), list(DEFAULT_PROPS["yrange"])]
        self.win = None
        self.canvas = None
        self.visible = False
        self._stamps = {}
        self._press = None
        self._key_press = {}
        self._drag_last = None
        if props:
            self.edit(**props)

    def _ms_attr(self, name):
        mapping = {"show": self.show, "hide": self.hide, "fresh": self.fresh,
                   "add": self.add, "implicit": self.implicit,
                   "delete": self.delete, "edit": self.edit}
        return mapping.get(name)

    def __repr__(self):
        return f"<graph {self.name!r} lines={len(self.lines)}>"

    # ---------- 声明层 ----------
    def _deps_of(self, f):
        return self.env.deps_of(f.body, exclude=set(f.params))

    def add(self, f, **kw):
        if not isinstance(f, FuncValue):
            raise MSError("E_TYPE", "add 的参数必须是函数")
        if len(f.params) != 1:
            raise MSError("E_ARITY", "add 的函数必须是一元函数 f(x)")
        compiled = self._compile(f)
        self.lines.append({"kind": "curve", "label": kw.get("label") or f.name,
                           "f": f, "deps": self._deps_of(f), "compiled": compiled,
                           "resolution": SAMPLE_N})
        return f"{f.name} added"

    def implicit(self, f, **kw):
        if not isinstance(f, FuncValue):
            raise MSError("E_TYPE", "implicit 的参数必须是函数 F(x, y)")
        if len(f.params) != 2:
            raise MSError("E_ARITY", "implicit 的函数必须是二元函数 F(x, y)")
        n = int(kw.get("resolution") or DEFAULT_IMPLICIT_N)
        compiled = self._compile(f)
        self.lines.append({"kind": "implicit", "label": kw.get("label") or f.name,
                           "f": f, "deps": self._deps_of(f), "compiled": compiled,
                           "resolution": n})
        return f"{f.name} implicit added"

    def _compile(self, f):
        try:
            return CompiledFn(self.env, f)
        except (CodegenUnsupported, MSError, SyntaxError):
            return None

    def delete(self, f):
        if isinstance(f, FuncValue):
            self.lines = [e for e in self.lines if e["f"] is not f]
        else:
            key = fmt(f)
            self.lines = [e for e in self.lines if e["label"] != key]
        return "deleted"

    def fresh(self):
        if self.visible and self.canvas is not None:
            self._record_stamps()
            t0 = time.perf_counter()
            self._draw()
            self._last_draw_ms = (time.perf_counter() - t0) * 1000.0
        return self.name

    def show(self):
        self.visible = True
        if self.win is None:
            self._build_window()
        else:
            self.win.deiconify()
        self.fresh()
        return self.name

    def hide(self):
        self.visible = False
        if self.win is not None:
            self.win.withdraw()
        return self.name

    def edit(self, **kw):
        for k, v in kw.items():
            if k not in EDIT_KEYS:
                raise MSError("E_TYPE", f"未知图属性 {k}")
            self.props[k] = v
        for key in ("xrange", "yrange"):
            v = self.props[key]
            if isinstance(v, (list, tuple)) and len(v) == 2:
                self.view[0 if key == "xrange" else 1] = [float(v[0]), float(v[1])]
        return "edited"

    # ---------- 响应式 ----------
    def _record_stamps(self):
        from .runtime import _dep_stamp
        stamps = {}
        for entry in self.lines:
            for d in entry["deps"]:
                cell = self.env.cells.get(d)
                if cell is not None:
                    stamps[d] = _dep_stamp(self.env, cell)
        self._stamps = stamps

    def poll(self):
        if not (self.visible and self.props["auto_fresh"] == "on"):
            return
        from .runtime import _dep_stamp
        for d, stamp in self._stamps.items():
            cell = self.env.cells.get(d)
            if cell is not None and _dep_stamp(self.env, cell) != stamp:
                self.fresh()
                return

    # ---------- 窗口 ----------
    def _build_window(self):
        root = _get_root()
        win = tk.Toplevel(root)
        win.title(self.name)
        win.geometry("760x560")
        canvas = tk.Canvas(win, bg="white", highlightthickness=0)
        canvas.pack(fill=tk.BOTH, expand=True)
        self.win, self.canvas = win, canvas

        canvas.bind("<Button-1>", self._on_press)
        canvas.bind("<ButtonRelease-1>", self._on_release)
        canvas.bind("<B1-Motion>", self._on_motion)
        canvas.bind("<MouseWheel>", self._on_wheel)
        canvas.bind("<Configure>", lambda e: self._draw())
        win.bind("<KeyPress>", self._on_key)
        win.bind("<KeyRelease>", self._on_key_release)
        win.protocol("WM_DELETE_WINDOW", self.hide)
        win.focus_set()

    # ---------- 坐标变换 ----------
    def _size(self):
        if self.canvas is None:
            return 760, 560
        return max(self.canvas.winfo_width(), 1), max(self.canvas.winfo_height(), 1)

    def to_data(self, px, py):
        w, h = self._size()
        x0, x1 = self.view[0]
        y0, y1 = self.view[1]
        return (x0 + (px / w) * (x1 - x0), y0 + (1 - py / h) * (y1 - y0))

    def to_px(self, x, y):
        w, h = self._size()
        x0, x1 = self.view[0]
        y0, y1 = self.view[1]
        return ((x - x0) / (x1 - x0) * w, h - (y - y0) / (y1 - y0) * h)

    # ---------- 事件 ----------
    def _fire(self, event, *args):
        if self.env is not None and self.env.router is not None:
            self.env.router.fire(event, *args)

    def _on_press(self, e):
        x, y = self.to_data(e.x, e.y)
        self._press = (time.perf_counter(), x, y)
        self._drag_last = (e.x, e.y)
        self._fire("mouse.left.press", self.name, x, y)

    def _on_release(self, e):
        if self._press is None:
            return
        t0, _, _ = self._press
        x, y = self.to_data(e.x, e.y)
        ms = (time.perf_counter() - t0) * 1000.0
        self._press = None
        self._drag_last = None
        self._fire("mouse.left.unpress", self.name, x, y, ms)

    def _on_motion(self, e):
        if self.props["zoom"] != "on" or self._drag_last is None:
            return
        dx, dy = e.x - self._drag_last[0], e.y - self._drag_last[1]
        self._drag_last = (e.x, e.y)
        w, h = self._size()
        x0, x1 = self.view[0]
        y0, y1 = self.view[1]
        sx, sy = (x1 - x0) / w, (y1 - y0) / h
        self.view[0] = [x0 - dx * sx, x1 - dx * sx]
        self.view[1] = [y0 + dy * sy, y1 + dy * sy]
        self._draw()

    def _on_wheel(self, e):
        if self.props["zoom"] != "on" or not (e.state & 0x0004):
            return
        self._zoom_at(e.x, e.y, 0.9 if e.delta > 0 else 1.1)

    def _zoom_at(self, px, py, factor):
        cx, cy = self.to_data(px, py)
        a, b = self.view[0]
        self.view[0] = [cx + (v - cx) * factor for v in (a, b)]
        a, b = self.view[1]
        self.view[1] = [cy + (v - cy) * factor for v in (a, b)]
        self._draw()

    def _on_key(self, e):
        keysym = e.keysym.lower()
        if keysym.startswith("f") and keysym[1:].isdigit():
            self._key_press[keysym] = time.perf_counter()
            self._fire(f"key.{keysym}.press", self.name)

    def _on_key_release(self, e):
        keysym = e.keysym.lower()
        if keysym.startswith("f") and keysym[1:].isdigit():
            t0 = self._key_press.pop(keysym, None)
            ms = (time.perf_counter() - t0) * 1000.0 if t0 else 0.0
            self._fire(f"key.{keysym}.unpress", self.name, ms)

    # ---------- 绘制 ----------
    def _draw(self):
        if self.canvas is None:
            return
        cv = self.canvas
        cv.delete("all")
        w, h = self._size()
        if self.props["grid"] == "on" and self.props["axes"] != "polar":
            self._draw_grid(cv)
        if self.props["axes"] == "rect":
            self._draw_axes_rect(cv)
        elif self.props["axes"] == "polar":
            self._draw_axes_polar(cv)
        for i, entry in enumerate(self.lines):
            color = COLORS[i % len(COLORS)]
            if entry["kind"] == "implicit":
                self._draw_implicit(cv, entry, color)
            else:
                self._draw_curve(cv, entry, color)
            cv.create_text(10, 12 + i * 15, text=entry["label"], fill=color,
                           anchor="nw", font=("TkDefaultFont", 9))

    # ---------- 曲线（普通函数） ----------
    def _eval_line(self, entry, var_val):
        """返回数值数组；compiled 优先，回退逐点解释。"""
        f = entry["f"]
        compiled = entry["compiled"]
        if compiled is not None:
            return np.asarray(compiled.eval_vals(**{compiled.vars[0]: var_val}), dtype=float)
        out = np.empty(len(var_val))
        for i, x in enumerate(var_val):
            v = f.env.eval(f.body, {f.params[0]: float(x)})
            out[i] = float(v) if (isinstance(v, (int, float)) and not is_undef(v)) else math.nan
        return out

    def _draw_curve(self, cv, entry, color):
        x0, x1 = self.view[0]
        xs = np.linspace(x0, x1, entry["resolution"])
        if self.props["axes"] == "polar":
            theta = np.linspace(0, 2 * math.pi, entry["resolution"])
            r = self._eval_line(entry, theta)
            xs_p, ys_p = r * np.cos(theta), r * np.sin(theta)
        else:
            ys_p = self._eval_line(entry, xs)
            xs_p = xs
        self._polyline(cv, xs_p, ys_p, color)

    def _polyline(self, cv, xs, ys, color):
        """按 nan 断开成多条 polyline，每条一次 create_line。"""
        if len(xs) == 0:
            return
        bad = (~np.isfinite(xs)) | (~np.isfinite(ys)) | (np.abs(ys) > 1e9)
        runs = []
        start = None
        for i in range(len(xs)):
            if bad[i]:
                if start is not None and i - start > 1:
                    runs.append((start, i))
                start = None
            elif start is None:
                start = i
        if start is not None and len(xs) - start > 1:
            runs.append((start, len(xs)))
        for a, b in runs:
            pts = []
            for x, y in zip(xs[a:b], ys[a:b]):
                px, py = self.to_px(x, y)
                pts.extend((px, py))
            if len(pts) >= 4:
                cv.create_line(*pts, fill=color, width=2)

    # ---------- 隐函数（marching squares） ----------
    def _eval_grid(self, entry, X, Y):
        f = entry["f"]
        compiled = entry["compiled"]
        if compiled is not None:
            return np.asarray(compiled.eval_vals(**{compiled.vars[0]: X,
                                                    compiled.vars[1]: Y}), dtype=float)
        Z = np.empty(X.shape)
        for i in range(X.shape[0]):
            for j in range(X.shape[1]):
                v = f.env.eval(f.body, {f.params[0]: float(X[i, j]),
                                        f.params[1]: float(Y[i, j])})
                Z[i, j] = float(v) if (isinstance(v, (int, float)) and not is_undef(v)) else math.nan
        return Z

    def _draw_implicit(self, cv, entry, color):
        n = entry["resolution"]
        x0, x1 = self.view[0]
        y0, y1 = self.view[1]
        xs = np.linspace(x0, x1, n)
        ys = np.linspace(y0, y1, n)
        X, Y = np.meshgrid(xs, ys)
        Z = self._eval_grid(entry, X, Y)
        Z = np.nan_to_num(Z, nan=1e18)
        segs = marching_squares(xs, ys, Z)
        for (ax, ay, bx, by) in segs:
            p1, p2 = self.to_px(ax, ay), self.to_px(bx, by)
            cv.create_line(p1[0], p1[1], p2[0], p2[1], fill=color, width=2)

    # ---------- 坐标轴 / 网格 ----------
    def _nice_step(self, span):
        if self.props["tick_mode"] == "manual":
            return float(self.props.get("tick_step") or 1.0)
        if self.props["grid_mode"] == "manual":
            return float(self.props.get("grid_step") or 1.0)
        raw = span / 8.0
        mag = 10 ** math.floor(math.log10(raw)) if raw > 0 else 1.0
        for mult in (1, 2, 5, 10):
            if raw <= mult * mag:
                return mult * mag
        return 10 * mag

    def _draw_grid(self, cv):
        w, h = self._size()
        x0, x1 = self.view[0]
        y0, y1 = self.view[1]
        step = self._nice_step(x1 - x0)
        color = "#dddddd"
        gx = math.ceil(x0 / step) * step
        while gx <= x1:
            p, _ = self.to_px(gx, 0)
            cv.create_line(p, 0, p, h, fill=color)
            gx += step
        gy = math.ceil(y0 / step) * step
        while gy <= y1:
            _, p = self.to_px(0, gy)
            cv.create_line(0, p, w, p, fill=color)
            gy += step

    def _draw_axes_rect(self, cv):
        w, h = self._size()
        x0, x1 = self.view[0]
        y0, y1 = self.view[1]
        ox, oy = self.to_px(0, 0)
        if y0 <= 0 <= y1:
            cv.create_line(0, oy, w, oy, fill="#555555", width=1)
        if x0 <= 0 <= x1:
            cv.create_line(ox, 0, ox, h, fill="#555555", width=1)
        if self.props["ticks"] == "on":
            step = self._nice_step(x1 - x0)
            gx = math.ceil(x0 / step) * step
            while gx <= x1:
                p, _ = self.to_px(gx, 0)
                cv.create_line(p, oy - 3, p, oy + 3, fill="#555555")
                if abs(gx) > 1e-9:
                    cv.create_text(p, oy + 10, text=self._fmt_tick(gx, step),
                                   font=("TkDefaultFont", 8), fill="#333333")
                gx += step
            gy = math.ceil(y0 / step) * step
            while gy <= y1:
                _, p = self.to_px(0, gy)
                cv.create_line(ox - 3, p, ox + 3, p, fill="#555555")
                if abs(gy) > 1e-9:
                    cv.create_text(ox + 22, p, text=self._fmt_tick(gy, step),
                                   font=("TkDefaultFont", 8), fill="#333333")
                gy += step

    def _draw_axes_polar(self, cv):
        w, h = self._size()
        cx, cy = self.to_px(0, 0)
        rmax = min(max(abs(v) for v in self.view[0]), max(abs(v) for v in self.view[1]))
        rpx = min(w, h) / 2 * 0.92
        step = self._nice_step(rmax)
        r = step
        while r <= rmax:
            px = r / rmax * rpx
            cv.create_oval(cx - px, cy - px, cx + px, cy + px, outline="#cccccc")
            cv.create_text(cx + px + 12, cy, text=self._fmt_tick(r, step),
                           font=("TkDefaultFont", 8), fill="#333333")
            r += step
        for k in range(12):
            th = k * math.pi / 6
            cv.create_line(cx, cy, cx + rpx * math.cos(th), cy - rpx * math.sin(th),
                           fill="#dddddd")

    def _fmt_tick(self, v, step):
        digits = max(0, -int(math.floor(math.log10(step))) if step < 1 else 0)
        return f"{v:.{digits}f}"


# ---------- marching squares ----------

# 角位: TL=1, TR=2, BR=4, BL=8；边: 0=Top(TL-TR) 1=Right(TR-BR) 2=Bottom(BL-BR) 3=Left(TL-BL)
CASE_EDGES = {
    1: ((3, 0),), 2: ((0, 1),), 3: ((3, 1),), 4: ((1, 2),),
    5: ((3, 0), (1, 2)), 6: ((0, 2),), 7: ((3, 2),),
    8: ((2, 3),), 9: ((0, 2),), 10: ((0, 1), (2, 3)),
    11: ((1, 2),), 12: ((1, 3),), 13: ((0, 1),), 14: ((0, 3),),
}

EDGE_CORNERS = {
    0: ((0, 0), (0, 1)),   # TL - TR
    1: ((0, 1), (1, 1)),   # TR - BR
    2: ((1, 0), (1, 1)),   # BL - BR
    3: ((0, 0), (1, 0)),   # TL - BL
}


def marching_squares(xs, ys, Z):
    """等值线 F=0。Z[i,j] 在 (xs[j], ys[i])。返回 [(x1,y1,x2,y2), ...]。"""
    if Z.shape[0] < 2 or Z.shape[1] < 2:
        return []
    tl = Z[:-1, :-1]
    tr = Z[:-1, 1:]
    bl = Z[1:, :-1]
    br = Z[1:, 1:]
    cases = ((tl < 0).astype(np.uint8)
             | ((tr < 0).astype(np.uint8) << 1)
             | ((br < 0).astype(np.uint8) << 2)
             | ((bl < 0).astype(np.uint8) << 3))
    mask = (cases > 0) & (cases < 15)
    ii, jj = np.nonzero(mask)
    segs = []
    for i, j in zip(ii.tolist(), jj.tolist()):
        case = int(cases[i, j])
        vals = {"TL": tl[i, j], "TR": tr[i, j], "BR": br[i, j], "BL": bl[i, j]}
        for pair in CASE_EDGES[case]:
            pts = []
            for edge in pair:
                (di1, dj1), (di2, dj2) = EDGE_CORNERS[edge]
                gi1, gj1 = i + di1, j + dj1
                gi2, gj2 = i + di2, j + dj2
                v1, v2 = Z[gi1, gj1], Z[gi2, gj2]
                if v1 == v2:
                    t = 0.5
                else:
                    t = v1 / (v1 - v2)
                px = xs[gj1] + t * (xs[gj2] - xs[gj1])
                py = ys[gi1] + t * (ys[gi2] - ys[gi1])
                pts.append((px, py))
            segs.append((pts[0][0], pts[0][1], pts[1][0], pts[1][1]))
    return segs


# ---------- 事件路由 ----------

class EventRouter:
    def __init__(self, env):
        self.env = env
        self.bindings = {}

    def bond(self, event, func):
        if event not in KNOWN_EVENTS:
            raise MSError("E_EVENT", f"未知事件 {event}",
                          detail="可用: mouse.left.press/unpress, key.f1..f12 press/unpress")
        if not isinstance(func, FuncValue):
            raise MSError("E_TYPE", "bond 只能绑定函数")
        self.bindings.setdefault(event, []).append(func)

    def fire(self, event, *args):
        for f in self.bindings.get(event, []):
            try:
                if len(args) != len(f.params):
                    raise MSError("E_ARITY",
                                  f"{f.name} 需要 {len(f.params)} 个参数，事件 {event} 提供 {len(args)} 个")
                f.env.eval(f.body, dict(zip(f.params, args)))
            except MSError as e:
                print(f"  [回调错误] {e}")
            except Exception as e:
                print(f"  [回调错误] {f.name}: {e}")


def mouse_ns():
    return {"left": {"press": "mouse.left.press", "unpress": "mouse.left.unpress"}}


def key_ns():
    out = {}
    for k in range(1, 13):
        out[f"f{k}"] = {"press": f"key.f{k}.press", "unpress": f"key.f{k}.unpress"}
    return out


def poll_all():
    for w in WINDOWS:
        w.poll()
    if _root is not None:
        _root.after(80, poll_all)


def start_polling():
    if _root is not None:
        _root.after(80, poll_all)


def run_mainloop(hold=False):
    active = any(w.visible for w in WINDOWS)
    if _root is None or (not active and not hold):
        return False
    start_polling()
    _root.mainloop()
    return True
