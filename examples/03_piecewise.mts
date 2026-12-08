// 分段函数：v2 唯一的条件结构（没有 if/while）

g(x) = piecewise {
    x < 0        -> -x
    x in [0, 1]  -> x^2
    else         -> 2x - 1
}

a = g(-2)      // 2
b = g(0.5)     // 0.25
c = g(3)       // 5

// 逻辑运算也能用在条件里
h(x) = piecewise {
    x > 0 and x < 1 -> 1 / x
    else -> 0
}
d = h(0.5)     // 2
e = h(5)       // 0
