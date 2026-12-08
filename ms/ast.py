"""Math Script v2 AST。"""

from dataclasses import dataclass, field
from typing import Optional


@dataclass
class Node:
    line: int = 0
    col: int = 0


@dataclass
class Num(Node):
    value: object = 0.0


@dataclass
class Str(Node):
    value: str = ""


@dataclass
class Name(Node):
    id: str = ""


@dataclass
class Unary(Node):
    op: str = ""
    operand: Optional[Node] = None


@dataclass
class Binary(Node):
    op: str = ""
    left: Optional[Node] = None
    right: Optional[Node] = None


@dataclass
class Compare(Node):
    op: str = ""
    left: Optional[Node] = None
    right: Optional[Node] = None


@dataclass
class Logic(Node):
    op: str = ""            # and / or / not
    left: Optional[Node] = None
    right: Optional[Node] = None


@dataclass
class Call(Node):
    callee: Optional[Node] = None
    args: list = field(default_factory=list)
    kwargs: dict = field(default_factory=dict)


@dataclass
class Attr(Node):
    obj: Optional[Node] = None
    name: str = ""


@dataclass
class Index(Node):
    obj: Optional[Node] = None
    idx: Optional[Node] = None       # 通常为 list 字面量节点


@dataclass
class TableLit(Node):
    elements: list = field(default_factory=list)


@dataclass
class DynTable(Node):
    inner: Optional[Node] = None
    mode: str = "dyn"          # dyn（可变+阻断）| live（可变+传播）


@dataclass
class RangeExpr(Node):
    start: Optional[Node] = None
    end: Optional[Node] = None


@dataclass
class Branch(Node):
    cond: Optional[Node] = None
    expr: Optional[Node] = None


@dataclass
class Piecewise(Node):
    branches: list = field(default_factory=list)
    else_expr: Optional[Node] = None


# 语句

@dataclass
class Bind(Node):
    name: str = ""
    expr: Optional[Node] = None


@dataclass
class FuncDef(Node):
    name: str = ""
    params: list = field(default_factory=list)
    expr: Optional[Node] = None


@dataclass
class ExprStmt(Node):
    expr: Optional[Node] = None


@dataclass
class Program(Node):
    statements: list = field(default_factory=list)


def walk(node):
    if node is None:
        return
    yield node
    if isinstance(node, Unary):
        yield from walk(node.operand)
    elif isinstance(node, (Binary, Compare)):
        yield from walk(node.left)
        yield from walk(node.right)
    elif isinstance(node, Logic):
        yield from walk(node.left)
        if node.right is not None:
            yield from walk(node.right)
    elif isinstance(node, Call):
        yield from walk(node.callee)
        for a in node.args:
            yield from walk(a)
        for a in node.kwargs.values():
            yield from walk(a)
    elif isinstance(node, Attr):
        yield from walk(node.obj)
    elif isinstance(node, Index):
        yield from walk(node.obj)
        yield from walk(node.idx)
    elif isinstance(node, (TableLit,)):
        for e in node.elements:
            yield from walk(e)
    elif isinstance(node, DynTable):
        yield from walk(node.inner)
    elif isinstance(node, RangeExpr):
        yield from walk(node.start)
        yield from walk(node.end)
    elif isinstance(node, Piecewise):
        for b in node.branches:
            yield from walk(b.cond)
            yield from walk(b.expr)
        yield from walk(node.else_expr)
    elif isinstance(node, (Bind, FuncDef, ExprStmt)):
        yield from walk(node.expr)
    elif isinstance(node, Program):
        for s in node.statements:
            yield from walk(s)
