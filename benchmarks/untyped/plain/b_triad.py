def triad(n, reps):
    a = [0.0] * n
    b = [i * 0.5 for i in range(n)]
    c = [i * 0.25 for i in range(n)]
    for r in range(reps):
        for i in range(n):
            a[i] = b[i] + 3.0 * c[i]
        for i in range(n):
            b[i] = a[i] * 0.5 + c[i]
    return a[n - 1] + b[n // 2]

def run():
    return triad(4000, 200)
