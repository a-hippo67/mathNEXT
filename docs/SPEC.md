# Math Script (.mts) — MathBOMB v2 语言规范

> v2 与 v1 是几乎完全不同的东西，并行开发。解释器纯 Python + Tkinter（零第三方依赖）。
> 本文件是 v2 的真相来源。

---

## 1. 核心思想

**响应式**。没有 if、while、for。逻辑用**分段函数**表达，循环语义由
**sum / int / dif / lim** 四个高数 API 承担。交互用 **bond** 把函数绑到键鼠事件。

**每个 graph 拥有一个独立窗口。**

---

## 2. 数据模型：数与表

只有一种变量——**表**。零维表是数，一维表是数组，二维表是矩阵，以此类推（n 维张量）。

### 2.0 三种表的可变性（关键语义）

| 种类 | 写法 | 内容可变 | 下游传播 |
|---|---|---|---|
| 静态表（默认） | `t = [1,2,3]` | ✗ 不可 set | **阻断**。一次设置后，除非再次显式声明（重绑定名字），不随任何响应改变——即使它由表达式构成（`t=[a,b]` 中 a 变了 t 也不重算），也不通知下游 |
| 动态表 | `d = dyn [1,2,3]` | ✓ `set(d,[i],v)` | **阻断**。内容可以被程序（如 bond 回调）修改，但下游不自动重算；需要 `gr.fresh()` 手动刷新读取最新内容 |
| 活态表 | `d = live [1,2,3]` | ✓ `set(d,[i],v)` | **不阻断**。set 修改内容后，依赖它的函数自动重算、图自动刷新（受 auto_fresh 控制） |

- 数永远动态：重绑定 `a = 5` 触发所有依赖重算。
- 表绑定一律只求值一次（冻结自身）；显式重绑定穿透冻结并传播一次。
- 图的 `fresh()` 永远按当前表内容强制重采样，因此「动态表 + 手动 fresh」是合法的控帧方式。

### 2.1 表运算
- **同维表相加**：各维线度扩展至最大，缺位补 0。
  `[1,2] + [1,2,3] = [2,4,3]`；`[[1],[1,2]] + [[1,2],[1]]` → 第一维线度 2、第二维线度 2。
- **不同维表不能运算**：报 `E_DIM`。数（0 维）与表运算按广播处理（对每个元素作用）。
- `- * /` 同规则。

### 2.2 表 API
| 函数 | 语义 |
|---|---|
| `size(t)` | 返回一维表，各元素是原表对应维度的线度 |
| `locate(t, v)` | 判断数 v 在表的哪一格，输出一维表，线度 = 原表维度，如 `[1,0,2]`；未找到返回空表 `[]`（线度 0）；多处匹配返回第一处 |
| `get(t, [i,j,...])` | 按索引取元素（索引是一维表） |
| `set(dyn_t, [i,j,...], v)` | 修改动态表元素，触发响应式传播；返回 v |
| `make(n1,n2,..., v)` | 生成 n1×n2×... 的全 v 表 |
| `range(a, b)` | `[a, a+1, ..., b]`（b<a 时为空表） |

---

## 3. 控制流：只有分段函数

```
g(x) = piecewise {
    x < 0       -> -x
    x >= 0      -> x^2
    else        -> 1
}
```
条件表达式支持 `== != < <= > >= and or not`，以及 `x in [a, b]`（区间判断，
两元素表）与 `x in {…}` 风格的表成员判断（任意元素数）。没有 else 且无分支
命中 → 结果 undefined。

---

## 4. 高等数学 API（替代循环）

| API | 语义 | 说明 |
|---|---|---|
| `sum(e(i), i, a..b)` | 对 `a..b` 整数逐个求 e(i) 的和 | 也接受表：`sum(e, i, [1,2,3])` 对表元素求 |
| `int(f, x, a, b)` | 定积分 | Simpson 法 400 段 |
| `dif(f, x, a)` | f 在 a 处的导数 | 中心差分 h=1e-5 |
| `lim(f, x, a)` | x→a 的极限 | 两侧各 8 级逼近，左右极限不一致 → nan |

这些都是**响应式**的：其依赖变化时，包含它们的表达式/图会重算——这就是 v2 的"循环"。

---

## 5. 图形系统

**每个 graph 一个独立窗口**（Tkinter Toplevel + Canvas），窗口题头默认为图名，内容空白，默认隐藏。

```
gr = graph.new("demo")        // 创建，隐藏，空白，题头 "demo"
gr.add(f)                     // 添加线（不刷新）；f 是一元函数 f(x)
gr.implicit(F)                // 添加隐函数线 F(x,y)=0（不刷新）
gr.implicit(F, resolution=200)
gr.delete(f)                  // 删除线（不刷新）
gr.fresh()                    // 手动刷新
gr.show()                     // 显示窗口
gr.hide()                     // 隐藏窗口
```

**性能**：表达式在 add/implicit 时编译为 numpy 向量化代码——普通函数整条
曲线一次求值，隐函数整个网格一次求值 + marching squares 等值线提取。
900 点曲线 + 180×180 隐函数全链路 < 10ms 量级。无法向量化的表达式自动
回退逐点解释（正确性优先）。

**响应式自动刷新**：被 add 的函数依赖发生变化时，图自动 fresh。
默认开启；`gr.edit(auto_fresh=off)` 关闭。

### 5.1 edit 属性全集
```
gr.edit(
    axes=rect,            // rect 直角 | polar 极坐标 | off 无
    ticks=on,             // 坐标轴刻度线
    tick_mode=auto,       // auto | manual（配合 tick_step=0.5）
    grid=on,              // 网格
    grid_mode=auto,       // auto | manual（配合 grid_step=1）
    xrange=[-5,5],
    yrange=[-5,5],
    zoom=on,              // 允许 Ctrl+滚轮缩放、鼠标拖动平移画布
    auto_fresh=on
)
```
`on/off/auto/manual/rect/polar` 是内置常量。

### 5.2 bond：函数绑定键鼠
```
f.bond(mouse.left.press)      // f(graph_name, x, y)          x,y 为图上数据坐标
f.bond(mouse.left.unpress)    // f(graph_name, x, y, ms)      ms 为按住时长
g.bond(key.f1.press)          // g(graph_name)
g.bond(key.f1.unpress)        // g(graph_name, ms)
```
- 绑定是**全局**的：事件发生时回调所有绑定函数，第一参数是事件发生的图名字符串。
- 支持键 `key.f1` … `key.f12`；鼠标 `mouse.left.press/unpress`。
- 回调抛错不崩窗口，打印诊断。

---

## 6. 错误码
| 码 | 含义 |
|---|---|
| E_PARSE | 语法错误 |
| E_DIM | 表维度不匹配 |
| E_INDEX | 索引越界/维数不对 |
| E_ARITY | 参数个数错误 |
| E_FORWARD_REF | 引用未声明名字 |
| E_TYPE | 类型错误（如对静态表 set） |
| E_EVENT | 未知事件名 |

---

## 7. CLI

```
python mathscript.py run file.mts          # 执行；有窗口/绑定则进入事件循环
python mathscript.py run file.mts --hold   # 强制保持事件循环
python mathscript.py check file.mts        # 静态检查
python mathscript.py repl
```

---

## 8. 实现边界（诚实记录）
- 极坐标下曲线按 r=f(θ), θ∈[0,2π] 绘制，网格为同心圆+射线。
- 交互缩放/平移只改变视图窗口（视觉范围），不回写 xrange/yrange 属性。
- 动态表 set 是唯一的可变操作；表没有 append/insert，变长请重绑定或预分配 make()。
