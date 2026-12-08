import unittest

from ms.errors import MSError
from ms.tensor import Tensor, DynTensor, fmt, t_add, t_get, t_set, locate


class TensorTests(unittest.TestCase):
    def test_nested_shape(self):
        t = Tensor([1, 2, 3, 4], (2, 2))
        self.assertEqual(t.to_nested(), [[1, 2], [3, 4]])
        self.assertEqual(t.dim, 2)

    def test_same_dim_extend_with_zero(self):
        a = Tensor([1, 2], (2,))
        b = Tensor([4, 5, 6, 7], (4,))
        c = t_add(a, b)
        self.assertEqual(c.to_nested(), [5, 7, 6, 7])  # [1,2,0,0]+[4,5,6,7]

    def test_dim_mismatch_rejected(self):
        # 一维 vs 二维才是不同维表
        with self.assertRaises(MSError) as cm:
            t_add(Tensor([1, 2], (2,)), Tensor([1, 2, 3, 4], (2, 2)))
        self.assertEqual(cm.exception.code, "E_DIM")

    def test_scalar_broadcast(self):
        c = t_add(2, Tensor([1, 2, 3], (3,)))
        self.assertEqual(c.to_nested(), [3, 4, 5])

    def test_locate(self):
        m = Tensor([1, 2, 3, 4], (2, 2))
        self.assertEqual(locate(m, 3).to_nested(), [1.0, 0.0])
        self.assertEqual(locate(m, 9).to_nested(), [])  # 未找到：空表

    def test_get_set(self):
        d = DynTensor([1, 2, 3], (3,))
        self.assertEqual(t_get(d, Tensor([1], (1,))), 2)
        t_set(d, Tensor([1], (1,)), 9.0)
        self.assertEqual(d.data[1], 9)
        self.assertEqual(d.version, 1)

    def test_set_static_rejected(self):
        with self.assertRaises(MSError) as cm:
            t_set(Tensor([1, 2], (2,)), Tensor([0], (1,)), 5.0)
        self.assertEqual(cm.exception.code, "E_TYPE")

    def test_fmt(self):
        self.assertEqual(fmt(Tensor([1.0, 2.5], (2,))), "[1.0, 2.5]")


if __name__ == "__main__":
    unittest.main()
