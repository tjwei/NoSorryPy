def wordcount(words, reps):
    best = 0
    for _ in range(reps):
        d = {}
        for w in words:
            d[w] = d.get(w, 0) + 1
        for w, c in d.items():
            best = max(best, c * 1000 + len(d))
    return best
WORDS = ['w' + str(i * i % 5003) for i in range(100000)]

def run():
    return wordcount(WORDS, 5)
