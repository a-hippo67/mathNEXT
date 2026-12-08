// 图：普通函数 + 隐函数 + 响应式自动刷新
// 运行: python mathscript.py run examples/04_graph.mts
//（a = 2 时 gr 窗口自动刷新；Ctrl+滚轮缩放、拖动平移）

gr = graph.new("demo")            // 独立窗口，题头 "demo"，空白，隐藏

a = 1
line1(x) = a * sin(x)
line2(x) = x^2 / 8
circle(x, y) = x^2 + y^2 - 9

gr.add(line1)
gr.add(line2)
gr.implicit(circle, resolution=200)

gr.edit(xrange=[-6.28, 6.28], yrange=[-4, 4], grid=on, ticks=on)
gr.show()

a = 2                             // 活态重绑定 → 图自动刷新
