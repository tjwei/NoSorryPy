def make_table():
    t = []
    for i in range(256):
        c = i
        for _ in range(8):
            c = c >> 1 ^ 3988292384 if c & 1 else c >> 1
        t.append(c)
    return t

def crc32(data, table):
    c = 4294967295
    for b in data:
        c = table[(c ^ b) & 255] ^ c >> 8
    return c ^ 4294967295
DATA = bytes((i * i % 251 for i in range(1000000)))

def run():
    return crc32(DATA, make_table())
