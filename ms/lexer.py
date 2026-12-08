"""Math Script v2 词法分析。"""

from dataclasses import dataclass
from .errors import MSError

KEYWORDS = {"dyn", "live", "piecewise", "else", "and", "or", "not", "in"}

OPERATORS = [
    "->", "..", "==", "!=", "<=", ">=", "&&", "||",
    "+", "-", "*", "/", "%", "^", "=", "<", ">", "!",
    "(", ")", "[", "]", "{", "}", ",", ";", ":", ".", "@",
]


@dataclass
class Token:
    type: str
    value: object
    line: int
    col: int

    def __repr__(self):
        return f"Token({self.type!r},{self.value!r},{self.line}:{self.col})"


def _ident_start(ch):
    return ch == "_" or ch.isalpha()


def _ident_part(ch):
    return ch == "_" or ch.isalnum()


class Lexer:
    def __init__(self, src):
        self.src = src
        self.i = 0
        self.line = 1
        self.col = 1

    def _adv(self, n=1):
        for _ in range(n):
            if self.i >= len(self.src):
                return
            if self.src[self.i] == "\n":
                self.line += 1
                self.col = 1
            else:
                self.col += 1
            self.i += 1

    def _peek(self, k=0):
        j = self.i + k
        return self.src[j] if j < len(self.src) else ""

    def tokenize(self):
        out = []
        while self.i < len(self.src):
            ch = self._peek()
            if ch in " \t\r\n":
                self._adv()
                continue
            if ch == "/" and self._peek(1) == "/":
                while self.i < len(self.src) and self._peek() != "\n":
                    self._adv()
                continue
            line, col = self.line, self.col
            if ch == '"':
                out.append(Token("STRING", self._string(), line, col))
                continue
            if ch.isdigit() or (ch == "." and self._peek(1).isdigit()):
                out.append(self._number(line, col))
                continue
            if _ident_start(ch):
                word = self._ident()
                if word == "π":
                    out.append(Token("NUMBER", 3.141592653589793, line, col))
                elif word in KEYWORDS:
                    out.append(Token("KEYWORD", word, line, col))
                else:
                    out.append(Token("IDENT", word, line, col))
                continue
            op = None
            for cand in OPERATORS:
                if self.src.startswith(cand, self.i):
                    op = cand
                    break
            if op is None:
                raise MSError("E_PARSE", f"无法识别的字符 {ch!r}", line, col)
            self._adv(len(op))
            out.append(Token("OP", op, line, col))
        out.append(Token("EOF", None, self.line, self.col))
        return out

    def _string(self):
        self._adv()
        buf = []
        while self.i < len(self.src):
            ch = self._peek()
            if ch == '"':
                self._adv()
                return "".join(buf)
            if ch == "\\":
                self._adv()
                esc = self._peek()
                buf.append({"n": "\n", "t": "\t", '"': '"', "\\": "\\"}.get(esc, esc))
                self._adv()
            else:
                buf.append(ch)
                self._adv()
        raise MSError("E_PARSE", "字符串未闭合", self.line, self.col)

    def _ident(self):
        start = self.i
        while self.i < len(self.src) and _ident_part(self._peek()):
            self._adv()
        return self.src[start:self.i]

    def _number(self, line, col):
        start = self.i
        seen_dot = seen_exp = False
        while self.i < len(self.src):
            ch = self._peek()
            if ch.isdigit():
                self._adv()
            elif ch == "." and not seen_dot and not seen_exp:
                if self._peek(1) == ".":
                    break
                seen_dot = True
                self._adv()
            elif ch in "eE" and not seen_exp:
                seen_exp = True
                self._adv()
                if self._peek() in "+-":
                    self._adv()
            else:
                break
        text = self.src[start:self.i]
        try:
            return Token("NUMBER", float(text) if (seen_dot or seen_exp) else int(text), line, col)
        except ValueError:
            raise MSError("E_PARSE", f"非法数字 {text}", line, col)


def tokenize(src):
    return Lexer(src).tokenize()
