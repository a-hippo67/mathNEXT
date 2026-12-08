"""Math Script v2 递归下降解析器。"""

from . import ast as A
from .errors import MSError
from .lexer import Token, tokenize

CMP_OPS = {"==", "!=", "<", "<=", ">", ">=", "in"}


class Parser:
    def __init__(self, tokens=None, source=""):
        self.tokens = tokens if tokens is not None else tokenize(source)
        self.source = source
        self.i = 0
        self.prev = Token("EOF", None, 0, 0)

    def peek(self, k=0):
        j = min(self.i + k, len(self.tokens) - 1)
        return self.tokens[j]

    def at(self, value, type_=None):
        t = self.peek()
        return t.value == value and (type_ is None or t.type == type_)

    def advance(self):
        t = self.peek()
        if t.type != "EOF":
            self.i += 1
            self.prev = t
        return t

    def match(self, value, type_=None):
        if self.at(value, type_):
            return self.advance()
        return None

    def expect(self, value, type_=None):
        t = self.peek()
        if t.value == value and (type_ is None or t.type == type_):
            return self.advance()
        got = t.value if t.value is not None else "EOF"
        raise MSError("E_PARSE", f"期望 {value!r}，得到 {got!r}", t.line, t.col)

    def expect_ident(self):
        t = self.peek()
        if t.type != "IDENT":
            raise MSError("E_PARSE", f"期望标识符，得到 {t.value!r}", t.line, t.col)
        return self.advance()

    def err(self, msg, tok=None):
        t = tok or self.peek()
        raise MSError("E_PARSE", msg, t.line, t.col)

    # ---------- 程序 ----------
    def parse(self):
        prog = A.Program(self.peek().line, self.peek().col)
        while self.peek().type != "EOF":
            if self.match(";"):
                continue
            prog.statements.append(self.statement())
        return prog

    def statement(self):
        t = self.peek()
        if t.type == "IDENT" and self.peek(1).value == "(":
            save = self.i
            try:
                return self.func_stmt()
            except MSError:
                self.i = save
        if t.type == "IDENT" and self.peek(1).value == "=":
            return self.bind_stmt()
        return A.ExprStmt(t.line, t.col, self.expr())

    def bind_stmt(self):
        t = self.expect_ident()
        self.advance()  # '='
        return A.Bind(t.line, t.col, t.value, self.expr())

    def func_stmt(self):
        t = self.expect_ident()
        self.expect("(")
        params = []
        if not self.at(")"):
            while True:
                params.append(self.expect_ident().value)
                if not self.match(","):
                    break
        self.expect(")")
        self.expect("=")
        return A.FuncDef(t.line, t.col, t.value, params, self.expr())

    # ---------- 表达式 ----------
    def expr(self):
        return self.or_expr()

    def or_expr(self):
        node = self.and_expr()
        while self.at("or") or self.at("||"):
            t = self.advance()
            node = A.Logic(t.line, t.col, "or", node, self.and_expr())
        return node

    def and_expr(self):
        node = self.not_expr()
        while self.at("and") or self.at("&&"):
            t = self.advance()
            node = A.Logic(t.line, t.col, "and", node, self.not_expr())
        return node

    def not_expr(self):
        if self.at("not") or self.at("!"):
            t = self.advance()
            return A.Logic(t.line, t.col, "not", self.not_expr(), None)
        return self.compare()

    def compare(self):
        left = self.range_expr()
        while self.peek().value in CMP_OPS:
            t = self.advance()
            left = A.Compare(t.line, t.col, t.value, left, self.range_expr())
        return left

    def range_expr(self):
        node = self.add_expr()
        if self.match(".."):
            return A.RangeExpr(node.line, node.col, node, self.add_expr())
        return node

    def add_expr(self):
        node = self.mul_expr()
        while self.at("+") or self.at("-"):
            t = self.advance()
            node = A.Binary(t.line, t.col, t.value, node, self.mul_expr())
        return node

    def mul_expr(self):
        node = self.pow_expr()
        while self.at("*") or self.at("/") or self.at("%"):
            t = self.advance()
            node = A.Binary(t.line, t.col, t.value, node, self.pow_expr())
        return node

    def pow_expr(self):
        node = self.unary()
        if self.at("^"):
            t = self.advance()
            return A.Binary(t.line, t.col, "^", node, self.pow_expr())
        return node

    def unary(self):
        if self.at("-") or self.at("+"):
            t = self.advance()
            return A.Unary(t.line, t.col, t.value, self.unary())
        node = self.postfix()
        while self._implicit_mul():
            t = self.peek()
            node = A.Binary(t.line, t.col, "*", node, self.unary())
        return node

    def _implicit_mul(self):
        t = self.peek()
        if t.line != self.prev.line:
            return False
        return t.type == "NUMBER" or t.type == "IDENT" or t.value == "("

    def postfix(self):
        node = self.primary()
        while True:
            if self.at("("):
                t = self.advance()
                args, kwargs = self.call_args()
                node = A.Call(node.line, node.col, node, args, kwargs)
            elif self.at("["):
                t = self.advance()
                items = []
                if not self.at("]"):
                    while True:
                        items.append(self.expr())
                        if not self.match(","):
                            break
                self.expect("]")
                node = A.Index(t.line, t.col, node, A.TableLit(t.line, t.col, items))
            elif self.at("."):
                t = self.advance()
                name = self.expect_ident()
                node = A.Attr(t.line, t.col, node, name.value)
            else:
                break
        return node

    def call_args(self):
        args, kwargs = [], {}
        if self.at(")"):
            self.advance()
            return args, kwargs
        while True:
            if self.peek().type == "IDENT" and self.peek(1).value == "=":
                k = self.advance().value
                self.advance()
                kwargs[k] = self.expr()
            else:
                args.append(self.expr())
            if not self.match(","):
                break
        self.expect(")")
        return args, kwargs

    def primary(self):
        t = self.peek()
        if t.type == "NUMBER":
            self.advance()
            return A.Num(t.line, t.col, t.value)
        if t.type == "STRING":
            self.advance()
            return A.Str(t.line, t.col, t.value)
        if t.type == "IDENT":
            self.advance()
            return A.Name(t.line, t.col, t.value)
        if t.type == "KEYWORD" and t.value in ("dyn", "live"):
            self.advance()
            inner = self.primary()
            return A.DynTable(t.line, t.col, inner, t.value)
        if t.type == "KEYWORD" and t.value == "piecewise":
            return self.piecewise()
        if t.value == "(":
            self.advance()
            e = self.expr()
            self.expect(")")
            return e
        if t.value == "[":
            return self.table()
        if t.value == "-":
            self.advance()
            return A.Unary(t.line, t.col, "-", self.primary())
        self.err(f"意外的 token {t.value!r}", t)

    def table(self):
        t = self.expect("[")
        items = []
        if not self.at("]"):
            while True:
                items.append(self.expr())
                if not self.match(","):
                    break
        self.expect("]")
        return A.TableLit(t.line, t.col, items)

    def piecewise(self):
        t = self.advance()
        self.expect("{")
        branches = []
        other = None
        while not self.at("}"):
            if self.at("else"):
                self.advance()
                self.expect("->")
                other = self.expr()
                branches.append(A.Branch(t.line, t.col, A.Num(t.line, t.col, 1), other))
                break
            cond = self.expr()
            self.expect("->")
            val = self.expr()
            branches.append(A.Branch(t.line, t.col, cond, val))
            if self.match(",") or self.match(";"):
                continue
            if self.at("}"):
                break
            if self.peek().line > self.prev.line:
                continue
            self.err("分段分支之间需要换行或逗号", self.peek())
        self.expect("}")
        return A.Piecewise(t.line, t.col, branches, other)


def parse(src):
    return Parser(source=src).parse()
