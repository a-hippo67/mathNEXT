import math
import unittest

from ms.parser import parse
from ms.runtime import Env


class MathAPITests(unittest.TestCase):
    def ev(self, src):
        env = Env()
        env.execute(parse("f(x) = x^2\nsin1(x) = sin(x)"))
        return env.eval(parse(src).statements[0].expr)

    def test_sum(self):
        self.assertEqual(self.ev("sum(i^2, i, 1..10)"), 385)
        self.assertEqual(self.ev("sum(i, i, 1..100)"), 5050)

    def test_int(self):
        self.assertAlmostEqual(self.ev("int(f, x, 0, 3)"), 9.0, places=6)
        self.assertAlmostEqual(self.ev("int(sin1, x, 0, pi)"), 2.0, places=5)

    def test_dif(self):
        self.assertAlmostEqual(self.ev("dif(f, x, 2)"), 4.0, places=4)
        self.assertAlmostEqual(self.ev("dif(sin1, x, 0)"), 1.0, places=4)

    def test_lim(self):
        self.assertAlmostEqual(self.ev("lim(f, x, 0)"), 0.0, places=8)

    def test_sum_over_table(self):
        env = Env()
        env.execute(parse("t = [1, 2, 3]\ns = sum(i * 10, i, t)"))
        from ms.runtime import cell_get
        self.assertEqual(cell_get(env, env.cells["s"]), 60.0)


if __name__ == "__main__":
    unittest.main()
