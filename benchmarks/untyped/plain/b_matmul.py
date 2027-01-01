def matmul(n):
    a = [[(i - j) * (i + j) / n for j in range(n)] for i in range(n)]
    b = [[(i + 2 * j) / n for j in range(n)] for i in range(n)]
    tr = 0.0
    col = [0.0] * n
    for j in range(n):
        for k in range(n):
            col[k] = b[k][j]
        for i in range(n):
            row = a[i]
            s = 0.0
            for k in range(n):
                s += row[k] * col[k]
            tr += s
    return tr

def run():
    return matmul(200)
