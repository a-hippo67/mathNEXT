import unittest

from ms.errors import MSError
from ms.lexer import tokenize


class LexerTests(unittest.TestCase):
    def test_arrow_not_split(self):
        toks = tokenize("x < 0 -> -x")
        self.assertEqual([t.value for t in toks if t.type == "OP"], ["<", "->", "-"])

    def test_range_not_decimal(self):
        toks = tokenize("1..10")
        vals = [t.value for t in toks if t.type != "EOF"]
        self.assertEqual(vals, [1, "..", 10])

    def test_keywords(self):
        toks = tokenize("dyn live piecewise else and or not")
        self.assertEqual([t.value for t in toks if t.type == "KEYWORD"],
                         ["dyn", "live", "piecewise", "else", "and", "or", "not"])

    def test_pi(self):
        toks = tokenize("2π")
        self.assertAlmostEqual(toks[0].value, 2.0)
        self.assertAlmostEqual(toks[1].value, 3.141592653589793)

    def test_bad_char(self):
        with self.assertRaises(MSError):
            tokenize("a # b")


if __name__ == "__main__":
    unittest.main()
