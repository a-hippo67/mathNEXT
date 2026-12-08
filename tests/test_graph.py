import math
import time
import unittest

from ms.parser import parse
from ms.runtime import Env, cell_get
from ms.graph import GraphObj, EventRouter, marching_squares
from ms.tensor import Tensor

try:
    import tkinter as tk
    ROOT = tk.Tk()
    ROOT.withdraw()
    ROOT.update()
    HAS_TK = True
except tk.TclError:
    HAS_TK = False


@unittest.skipUnless(HAS_TK, "需要 Tk 显示环境")
class GraphTests(unittest.TestCase):
    def env(self, src):
        env = Env()
        env.execute(parse(src))
        return env

    def fv(self, env, name):
        from ms.runtime import cell_get
        return cell_get(env, env.cells[name])

    def test_graph_window_head_and_blank(self):
        env = self.env("a = 1")
        gr = GraphObj("demo", env=env)
        self.assertEqual(gr.name, "demo")
        self.assertEqual(len(gr.lines), 0)  # 内容空白
        gr.show()
        self.assertEqual(gr.win.title(), "demo")  # 题头 = 图名
        gr.hide()

    def test_add_compiles_and_draws(self):
        env = self.env("f(x) = sin(x)")
        gr = GraphObj("g1", env=env)
        gr.add(self.fv(env, "f"))
        self.assertTrue(gr.lines[0]["compiled"] is not None)
        gr.show()
        gr.fresh()
        self.assertGreater(len(gr.canvas.find_all()), 0)
        gr.hide()

    def test_implicit_circle(self):
        env = self.env("F(x, y) = x^2 + y^2 - 4")
        gr = GraphObj("g2", env=env)
        gr.implicit(self.fv(env, "F"), resolution=120)
        gr.show()
        gr.fresh()
        n_items = len(gr.canvas.find_all())
        self.assertGreater(n_items, 10)  # 圆被画出来了
        gr.hide()

    def test_bond_mouse_callback(self):
        src = ("lv = live [0]\n"
               "hits = live [0]\n"
               "onUp(gn, mx, my, ms) = piecewise {\n"
               "  else -> set(hits, [0], get(hits, [0]) + 1)\n"
               "}")
        env = self.env(src)
        gr = GraphObj("click", env=env)
        gr.show()
        onUp = self.fv(env, "onUp")
        onUp.bond(onUp, env, "mouse.left.unpress")
        router = env.router
        self.assertIn("mouse.left.unpress", router.bindings)
        router.fire("mouse.left.unpress", "click", 1.0, 2.0, 123.0)
        from ms.runtime import cell_get
        hits = cell_get(env, env.cells["hits"])
        self.assertEqual(hits.to_nested(), [1.0])
        router.fire("mouse.left.unpress", "click", 1.0, 2.0, 50.0)
        self.assertEqual(cell_get(env, env.cells["hits"]).to_nested(), [2.0])
        gr.hide()

    def test_bond_key_callback(self):
        src = ("n = live [0]\n"
               "onKey(gn) = piecewise {\n"
               "  else -> set(n, [0], get(n, [0]) + 1)\n"
               "}")
        env = self.env(src)
        onKey = self.fv(env, "onKey")
        onKey.bond(onKey, env, "key.f1.press")
        env.router.fire("key.f1.press", "somewhere")
        self.assertEqual(cell_get(env, env.cells["n"]).to_nested(), [1.0])

    def test_coord_roundtrip(self):
        env = self.env("a = 1")
        gr = GraphObj("g3", env=env, xrange=[-5, 5], yrange=[-5, 5])
        gr.show()
        for x, y in [(0, 0), (-3.2, 4.5), (2.5, -1.5)]:
            px, py = gr.to_px(x, y)
            dx, dy = gr.to_data(px, py)
            self.assertAlmostEqual(dx, x, places=6)
            self.assertAlmostEqual(dy, y, places=6)
        gr.hide()

    def test_auto_fresh_off(self):
        env = self.env("a = 1\nf(x) = a * x")
        gr = GraphObj("g4", env=env)
        gr.add(self.fv(env, "f"))
        gr.edit(auto_fresh="off")
        self.assertEqual(gr.props["auto_fresh"], "off")
        gr.show()
        gr.hide()


class PerfTests(unittest.TestCase):
    def test_vectorized_sampling_speed(self):
        env = Env()
        env.execute(parse("f(x) = sin(x) * x^2 + 3 * x"))
        fv = cell_get_f(env, "f")
        gr = GraphObj("perf", env=env)
        gr.add(fv)
        compiled = gr.lines[0]["compiled"]
        self.assertIsNotNone(compiled)
        import numpy as np
        xs = np.linspace(-10, 10, 900)
        t0 = time.perf_counter()
        for _ in range(50):
            compiled.eval_vals(x=xs)
        dt = (time.perf_counter() - t0) / 50 * 1000
        self.assertLess(dt, 10.0, f"900 点采样耗时 {dt:.2f}ms，应 <10ms")

    def test_implicit_grid_speed(self):
        env = Env()
        env.execute(parse("F(x, y) = x^3 + y^3 - 3 * x * y"))
        fv = cell_get_f(env, "F")
        gr = GraphObj("perf2", env=env)
        gr.implicit(fv, resolution=180)
        compiled = gr.lines[0]["compiled"]
        import numpy as np
        xs = np.linspace(-10, 10, 180)
        ys = np.linspace(-10, 10, 180)
        X, Y = np.meshgrid(xs, ys)
        t0 = time.perf_counter()
        for _ in range(20):
            Z = np.asarray(compiled.eval_vals(x=X, y=Y), dtype=float)
            segs = marching_squares(xs, ys, Z)
        dt = (time.perf_counter() - t0) / 20 * 1000
        self.assertGreater(len(segs), 50)
        self.assertLess(dt, 50.0, f"180x180 隐函数全链路 {dt:.2f}ms，应 <50ms")


def cell_get_f(env, name):
    from ms.runtime import cell_get
    return cell_get(env, env.cells[name])


if __name__ == "__main__":
    unittest.main()
