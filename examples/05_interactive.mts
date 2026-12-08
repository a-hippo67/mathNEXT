// 交互：bond 键鼠 + 活态表驱动图
// 运行: python mathscript.py run examples/05_interactive.mts
// 用鼠标在窗口里点击：显示点击点，松开后点计数 +1；F1 清空

gr = graph.new("click")

dots = live [[0, 0]]              // 活态表：修改后图自动刷新
count = live [0]

onUp(gn, mx, my, ms) = piecewise {
    else -> set(count, [0], get(count, [0]) + 1)
}
onPress(gn, mx, my) = piecewise {
    else -> 0
}

onUp.bond(mouse.left.unpress)
onPress.bond(mouse.left.press)
clearKey(gn) = piecewise {
    else -> set(count, [0], 0)
}
clearKey.bond(key.f1.press)

gr.edit(xrange=[-10, 10], yrange=[-10, 10])
gr.show()
