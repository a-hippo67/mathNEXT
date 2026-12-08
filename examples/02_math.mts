// 高等数学 API：sum / int / dif / lim（替代循环）

f(x) = x^2
s(x) = sin(x)

total = sum(i^2, i, 1..10)        // 385
acc   = sum(i * 10, i, [1, 2, 3]) // 60（对表逐元素）
area  = int(f, x, 0, 3)           // 9
slope = dif(f, x, 2)              // 4
one   = int(s, x, 0, pi)          // 2
dsin  = dif(s, x, 0)              // 1
near  = lim(f, x, 0)              // 0
