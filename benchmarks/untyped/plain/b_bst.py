class Node:

    def __init__(self, key, left, right):
        self.key = key
        self.left = left
        self.right = right

def insert(root, key):
    t = root
    while True:
        if key == t.key:
            return False
        if key < t.key:
            if t.left is None:
                t.left = Node(key, None, None)
                return True
            t = t.left
        else:
            if t.right is None:
                t.right = Node(key, None, None)
                return True
            t = t.right

def height(t):
    if t is None:
        return 0
    return 1 + max(height(t.left), height(t.right))

def bst(n):
    root = Node(1 << 30, None, None)
    x = 9
    added = 0
    for _ in range(n):
        x = x * 1103515245 + 12345 & 2147483647
        if insert(root, x):
            added += 1
    return (added, height(root))

def run():
    return bst(30000)
