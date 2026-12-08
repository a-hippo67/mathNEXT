import math
import unittest

from ms.errors import MSError
from ms.parser import parse
from ms.runtime import Env, cell_get
from ms.tensor import DynTensor, fmt


class RuntimeTests(unittest.TestCase):
    def env(self, src):
        env = Env()
        env.execute(parse(src))
        return env

    def get(self, env, name):
        return cell_get(env, env.cells[name])

    def test_number_reactive(self):
        env = self.env("a = 3\nb = a * 2\na = 5")
        self.assertEqual(self.get(env, "b"), 10)

    def test_static_table_freezes(self):
        env = self.env("a = 1\nb = 2\nt = [a, b]\na = 5")
        self.assertEqual(self.get(env, "t").to_nested(), [1.0, 2.0])

    def test_rebind_table_propagates_once(self):
        env = self.env("t = [1, 2]\nu = get(t, [0])\nt = [9, 9]")
        self.assertEqual(self.get(env, "u"), 9.0)

    def test_dynamic_table_blocks_propagation(self):
        env = self.env("d = dyn [1, 2]\nb = get(d, [0])")
        self.assertEqual(self.get(env, "b"), 1.0)      # 先建立求值快照
        env.execute(parse("set(d, [0], 9.0)"))
        self.assertEqual(self.get(env, "b"), 1.0)      # 动态表阻断下游

    def test_live_table_propagates(self):
        env = self.env("lv = live [1, 2]\nc = get(lv, [0])")
        self.assertEqual(self.get(env, "c"), 1.0)      # 先建立求值快照
        env.execute(parse("set(lv, [0], 9.0)"))
        self.assertEqual(self.get(env, "c"), 9.0)      # 活态表自动传播

    def test_piecewise_no_if(self):
        env = self.env("g(x) = piecewise {\n  x < 0 -> -x\n  else -> x^2\n}")
        self.assertEqual(env.eval(parse("g(-3)").statements[0].expr), 3)
        self.assertEqual(env.eval(parse("g(3)").statements[0].expr), 9)

    def test_forward_ref(self):
        with self.assertRaises(MSError):
            self.env("b = a\na = 1")

    def test_table_ops_in_expr(self):
        env = self.env("u = [1, 2] + [4, 5, 6, 7]\nm = [[1, 2], [3, 4]]")
        self.assertEqual(self.get(env, "u").to_nested(), [5.0, 7.0, 6.0, 7.0])
        self.assertEqual(self.get(env, "m").to_nested(), [[1.0, 2.0], [3.0, 4.0]])

    def test_locate_api(self):
        env = self.env("m = [[1, 2], [3, 4]]\nloc = locate(m, 3)")
        self.assertEqual(self.get(env, "loc").to_nested(), [1.0, 0.0])


if __name__ == "__main__":
    unittest.main()
