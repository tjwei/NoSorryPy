def gcd(a, b):
    while b:
        a, b = (b, a % b)
    return a

def total(n):
    s = 0
    for i in range(1, n):
        for j in range(i, n):
            s += gcd(i, j)
    return s

def run():
    return total(600)
