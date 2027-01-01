def nsieve(m):
    flags = [True] * m
    count = 0
    for i in range(2, m):
        if flags[i]:
            count += 1
            for j in range(i + i, m, i):
                flags[j] = False
    return count

def run():
    return nsieve(2000000)
