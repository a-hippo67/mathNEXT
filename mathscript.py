#!/usr/bin/env python
"""Math Script (.mts) 解释器入口。

用法:
    python mathscript.py run file.mts [--hold]
    python mathscript.py check file.mts
    python mathscript.py repl
"""

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from ms.errors import MSError
from ms.parser import parse
from ms.runtime import Env, cell_get
from ms.tensor import fmt

VERSION = "2.0.0"


def read_source(path):
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


def show_diagnostic(err, source):
    print(err.render(source), file=sys.stderr)


def run_file(path, hold=False, quiet=False):
    source = read_source(path)
    program = parse(source)
    env = Env()
    env.execute(program)

    if not quiet:
        for name in env.order:
            cell = env.cells[name]
            value = cell_get(env, cell)
            print(f"{name} = {fmt(value)}")

    from ms import graph as gmod
    return gmod.run_mainloop(hold=hold)


def cmd_run(args):
    ran = run_file(args.file, hold=args.hold)
    if not ran:
        print("（无可见窗口，程序结束）")


def cmd_check(args):
    source = read_source(args.file)
    program = parse(source)
    env = Env()
    env.execute(program)
    for cell in env.cells.values():
        cell_get(env, cell)
    print(f"检查通过: {args.file}")


def cmd_repl(args):
    env = Env()
    lines = []
    print(f"MathScript {VERSION} REPL  (exit/quit 退出)")
    while True:
        try:
            line = input("mts> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if line.lower() in ("exit", "quit", ":q"):
            break
        if not line:
            continue
        lines.append(line)
        source = "\n".join(lines)
        try:
            program = parse(source)
        except MSError as e:
            print(e.render(source))
            lines.pop()
            continue
        try:
            env.declare(program.statements[-1])
            last = program.statements[-1]
            if hasattr(last, "name") and last.name in env.cells:
                value = cell_get(env, env.cells[last.name])
                print(f"{last.name} = {fmt(value)}")
        except MSError as e:
            print(e.render(source))
            lines.pop()


def main(argv=None):
    parser = argparse.ArgumentParser(prog="mathscript", description="Math Script v2 解释器")
    parser.add_argument("-v", "--version", action="version", version=f"MathScript {VERSION}")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_run = sub.add_parser("run", help="执行程序")
    p_run.add_argument("file")
    p_run.add_argument("--hold", action="store_true", help="保持事件循环")
    p_run.add_argument("--quiet", action="store_true", help="不打印变量")
    p_run.set_defaults(func=cmd_run)

    p_check = sub.add_parser("check", help="静态检查")
    p_check.add_argument("file")
    p_check.set_defaults(func=cmd_check)

    p_repl = sub.add_parser("repl", help="交互解释器")
    p_repl.set_defaults(func=cmd_repl)

    args = parser.parse_args(argv)
    try:
        args.func(args)
    except MSError as e:
        source = read_source(args.file) if getattr(args, "file", None) else ""
        show_diagnostic(e, source)
        return 1
    except FileNotFoundError:
        print(f"文件不存在: {args.file}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
