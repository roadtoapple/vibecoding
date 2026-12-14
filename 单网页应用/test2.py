x = float(input())
sign, ans = 1, 0

if x < 0:
    sign = -1
    x = -x

low, high = min(1, x), max(1, x)

while abs(ans**3 - x) > 10**-3:
    ans = (low + high) / 2
    if ans**3 - x < 0:
        low = ans
    else:
        high = ans

print(sign * ans)