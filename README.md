# Math Script (.mts) — MathBOMB v2

响应式图形脚本语言。没有 if / while / for：逻辑用分段函数，循环语义用
`sum / int / dif / lim` 四个高数 API，交互用 `bond` 绑定键鼠。每个 graph
一个独立窗口。解释器纯 Python + Tkinter + numpy，零第三方服务。

与 v1（`../mathBOMB`）并行开发，几乎完全不同的东西。

## 快速开始

```bash
python mathscript.py run examples/01_tables.mts
python mathscript.py run examples/04_graph.mts        # 弹出图窗口
python mathscript.py run examples/05_interactive.mts  # 鼠标点击交互
python mathscript.py check examples/02_math.mts
python run_tests.py                                    # 36 项回归测试
```

## 语法速览

```mathscript
a = 3                       // 数，动态
t = [1, 2, 3]               // 静态表：冻结 + 阻断下游
d = dyn [1, 2, 3]           // 动态表：可 set，阻断下游
lv = live [0, 0]            // 活态表：可 set，自动传播下游
u = t + [4, 5, 6, 7]        // 同维线度扩展补 0 -> [5,7,6,7]
loc = locate(m, 3)          // 数在表的哪一格 -> [1, 0]

f(x) = x^2
s = sum(i^2, i, 1..10)      // 385
area = int(f, x, 0, 3)      // 9
slope = dif(f, x, 2)        // 4

g(x) = piecewise {
    x < 0       -> -x
    x in [0, 1] -> x^2
    else        -> 2x - 1
}

gr = graph.new("demo")      // 独立窗口，题头 = 图名，空白，隐藏
gr.add(f)                   // 普通函数线
gr.implicit(F)              // 隐函数 F(x,y)=0（marching squares）
gr.edit(xrange=[-5,5], grid=on, axes=rect, zoom=on)
gr.show()

onUp(gn, mx, my, ms) = piecewise { else -> 0 }
onUp.bond(mouse.left.unpress)
```

## 三种表（关键语义）

| 种类 | 写法 | 可 set | 下游传播 |
|---|---|---|---|
| 静态表 | `t = [...]` | ✗ | 阻断：不随任何响应改变，除非显式重绑定 |
| 动态表 | `d = dyn [...]` | ✓ | 阻断：改了但下游不自动重算，需手动 `fresh()` |
| 活态表 | `lv = live [...]` | ✓ | 不阻断：set 后下游自动重算、图自动刷新 |

## 性能

graph.py 的采样不在解释器里逐点算：表达式 AST 编译成 numpy 向量化代码，
- 普通函数：整条曲线（900 点）一次求值
- 隐函数：整个网格（180×180）一次求值 + marching squares 等值线
- 实测 2 条曲线 + 1 个隐函数全量重绘 < 6ms；响应式变化自动重绘（可关）

## 结构

```
mathscript.py        CLI（run / check / repl）
ms/
  lexer.py  ast.py  parser.py      词法/AST/解析
  tensor.py          n 维表（三种可变性、同维扩展补 0、locate）
  runtime.py         响应式 Cell、动态/活态传播、sum/int/dif/lim
  codegen.py         AST -> numpy 向量化编译
  graph.py           独立窗口、曲线/隐函数绘制、键鼠 bond、事件路由
  errors.py          带位置诊断
tests/               36 项 unittest（含 GUI 冒烟与性能断言）
examples/            5 个 .mts 示例
docs/SPEC.md         语言规范（真相来源）
```
