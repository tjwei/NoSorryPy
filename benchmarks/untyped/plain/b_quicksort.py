def quicksort(a, lo, hi):
    while lo < hi:
        p = a[(lo + hi) // 2]
        i = lo
        j = hi
        while i <= j:
            while a[i] < p:
                i += 1
            while a[j] > p:
                j -= 1
            if i <= j:
                a[i], a[j] = (a[j], a[i])
                i += 1
                j -= 1
        if j - lo < hi - i:
            quicksort(a, lo, j)
            lo = i
        else:
            quicksort(a, i, hi)
            hi = j

def bench(n):
    a = []
    x = 42
    for i in range(n):
        x = x * 1103515245 + 12345 & 2147483647
        a.append(x)
    quicksort(a, 0, n - 1)
    return (a[0], a[n // 2], a[n - 1])

def run():
    return bench(150000)
