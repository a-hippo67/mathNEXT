#!/usr/bin/env python
"""MathBOMB2 回归测试。退出码 0 = 全绿。"""

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)


def main():
    suite = unittest.TestLoader().discover(os.path.join(ROOT, "tests"),
                                           pattern="test_*.py", top_level_dir=ROOT)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    sys.exit(main())
