"""Math Script v2 诊断错误。"""

from dataclasses import dataclass
from typing import Optional


@dataclass
class MSError(Exception):
    code: str
    message: str
    line: int = 0
    col: int = 0
    detail: Optional[str] = None

    def __str__(self):
        return f"[{self.code}] {self.message}" + (f" (第 {self.line} 行, 第 {self.col} 列)" if self.line else "")

    def render(self, source=""):
        head = f"\033[31m[{self.code}]\033[0m {self.message}"
        if self.line:
            head += f"  (第 {self.line} 行, 第 {self.col} 列)"
        lines = source.splitlines() if source else []
        if 1 <= self.line <= len(lines):
            head += "\n    " + lines[self.line - 1] + "\n    " + " " * max(0, self.col - 1) + "^"
        if self.detail:
            head += "\n    " + self.detail
        return head
