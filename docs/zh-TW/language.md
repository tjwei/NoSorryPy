# 語言

[English](../language.md) | **繁體中文**

編譯的函數就是一般的 Python 加型別標註。同一個檔案也能直接在 CPython（`FASTPY_MODE=off`）或 PyPy 執行。

把 `@native` 寫在函數或類別上。沒有寫的仍是一般的 Python 函數，兩種可以互相呼叫。

## 型別

| 標註 | 在編譯後的程式裡 |
|---|---|
| `int` | 64 位元機器整數 |
| `float` | 64 位元浮點數，和 Python 相同 |
| `bool` | 一個位元組 |
| `str`、`bytes` | Python 自己的物件 |
| `list[int]`、`list[float]`、`list[bool]` | 數字本身，一個接一個 |
| `list[T]` | 參考，每一項都確定是 `T` |
| `dict[K, V]`、`set[T]`、`frozenset[T]` | 和 Python 相同，順序也相同 |
| `tuple[int, float]` | 裡面是數字時，直接放在暫存器 |
| 繼承 `NamedTuple` 的類別 | 同上 |
| `X \| None` | |
| `Callable[[int], int]` | 把函數當成值 |
| 加了 `@native` 的類別 | 固定的欄位，數字直接存放 |
| `buffer[T]`、`buffer[T, 2]` | 別人的記憶體，見 [NumPy 與 buffer](buffers.md) |
| `object` | 任何東西。由 Python 處理，速度也和 Python 一樣 |

參數要標註，類別的欄位也要。區域變數和回傳值通常不用，型別由程式內容得出。

較窄的數字（`i32`、`u8`、`u64`、`f32`……）可以從 `fastpy` 匯入。

## 整數

`int` 是 64 位元。放不下的結果會拋 `OverflowError`，不會默默繞回。迴圈仍然快，因為編譯器先試著證明數字放得下，證得出就省掉檢查。

對 2 的次方取餘數，照 Python 的習慣寫就好，不需要檢查：

```python
from fastpy import native


@native
def step(x: int) -> int:
    return (x * 1103515245 + 12345) & 0x7FFFFFFF


print(step(42))
```

```text
1250496027
```

需要更大的整數時有三種做法：

- 精確模式，見下節
- 用 `@jit` 代替 `@native`：整個函數使用和 Python 一樣沒有上限的整數
- 讓那個函數留給 Python

## 精確模式

```python
__fastpy_exact__ = True                    # 對這個模組的所有 @native 函數有效

from fastpy import native


@native
def power(x: int, n: int) -> int:
    r = 1
    for _ in range(n):
        r *= x
    return r


print(power(3, 30), power(3, 50))
```

```text
205891132094649 717897987691852588770249
```

數字放不下時，Python 從那個敘述接手，變數保持當時的值，做過的事不會重做。只要都放得下，代價很小：21 個官方程式在精確模式花 C 的 2.5 倍時間，預設模式是 2.3 倍。

在精確模式裡，參數的型別和標註不符也不是錯誤，會改由 Python 執行那個函數。

標註 `float` 的地方給了 `int`，在精確模式會保持 `int`。如果沒有人看得出差別，例如只拿去乘浮點數的係數，或只拿去和浮點數相加的 `return 0`，就沒有代價；其他情形從那裡起改由 Python 執行，常常發生就會很慢。可以把 `0` 改寫成 `0.0`，或指名允許這個差別：

```python
__fastpy_exact__ = True
__fastpy_relax__ = ("int_as_float",)       # 2 可以變成 2.0
```

其他一切仍然精確。有一種情形不包括在內：`@native` 類別的 `float` 欄位永遠存放 `float`。不使用精確模式時，`int` 在這些地方一律變成 `float`。

限制：`@native` 類別的欄位和原生 list 的內容，在精確模式裡也只有 64 位元。`async def` 和用到 `buffer` 的函數不編譯。

## list 與 dict

- 在編譯的函數裡，`[]`、`[0] * n`、`{}` 和推導式會建立原生容器。
- Python 傳進來的一般 `list`、`dict` 會先轉換，改動再寫回去，每一項約 10 ns。有型別不符的項目時，改由 Python 執行那個函數。精確模式下，若轉換花的時間比工作本身還多、由 Python 執行反而較快，也會改由 Python 執行（只有一個執行緒的程式，對 512 項以上的 list 與 dict 實際量時間決定）。
- 函數回傳的 `list[int]` 是原生 list。用起來、比較起來都像 list，但 `isinstance(x, list)` 是 `False`。在意的話用 `list(x)`。

## 類別

```python
from fastpy import native


@native
class Body:
    x: float
    v: float

    def __init__(self, x: float, v: float):
        self.x = x
        self.v = v

    def step(self, dt: float) -> None:
        self.x += self.v * dt


@native
def run(bodies: list[Body], steps: int) -> float:
    for _ in range(steps):
        for b in bodies:
            b.step(0.01)
    return sum(b.x for b in bodies)


print(round(run([Body(0.0, 1.0), Body(1.0, 2.0)], 1000), 6))
```

```text
31.0
```

- 只有標註過的欄位，每個欄位有固定的型別；指派別種型別會拋 `TypeError`。
- 沒有寫 `__init__` 時，會自動有一個依序接收各欄位的版本。
- 繼承、`super()`、`staticmethod`、`classmethod`、`__add__` 這類運算子、`__del__` 都可以用。
- 把一般的 list 指派給 `list[int]` 欄位會複製一份，並有 `RuntimeWarning` 提醒。

- 運算子的方法可以回傳 `NotImplemented`，接下來與 Python 相同：改問另一邊，還是不行就拋 `TypeError`。

### dataclass

把 `@native` 寫在 `@dataclass` 上面：

```python
from dataclasses import dataclass

from fastpy import native


@native
@dataclass(frozen=True, order=True)
class Point:
    x: int
    y: float = 0.5


@native
def below(n: int) -> int:
    k = 0
    for i in range(n):
        if Point(i % 7) < Point(3, 1.0):
            k += 1
    return k


print(below(1000), Point(2))
```

```text
572 Point(x=2, y=0.5)
```

`dataclasses` 產生的方法也會編譯：`__init__`、比較、`__hash__`，包括預設值、`field(default_factory=list)`、`__post_init__`、`frozen`、`order`、`slots` 與繼承。`asdict`、`replace`、`copy`、`pickle` 都能用。

- `@native` 一定要在上面。沒有寫的 dataclass 仍是一般類別，速度與 Python 相同。
- 交給 Python 的：建立有「只能用關鍵字」參數或 `InitVar` 的物件，以及 `__repr__`。
- 類別上的 `Point.y` 不是預設值。
- 自己有 `__eq__` 的物件（dataclass 都有）可以當編譯後 dict 的鍵與 set 的元素，條件是 `__eq__` 與 `__hash__` 只讀欄位，而且程式在 `__init__` 之後不再改這些欄位。其他情形由 Python 執行。
- 整數的 `k ** n` 在 `n` 不為負時是編譯後的整數。exact 程式遇到負的 `n` 時由 Python 接手；預設模式只在看得出 `n` 不為負時才這樣編譯（`2 ** len(xs)`、`2 ** (n & 63)`、`range` 的 `i`）。

### NamedTuple

繼承 `NamedTuple` 的類別不需要加裝飾器。在編譯後的程式裡，欄位是分開的值，和 tuple 一樣；只有 Python 可能看到它，或要放進 list、dict 時，才會建立物件：

```python
from typing import NamedTuple

from fastpy import native


class Point(NamedTuple):
    x: int
    y: float = 0.5


@native
def total(n: int) -> float:
    s = 0.0
    for i in range(n):
        p = Point(i)
        s += p.x * p.y
    return s


@native
def points(n: int) -> list[Point]:
    return [Point(i, y=i * 0.5) for i in range(n)]


print(total(1000), points(2))
```

```text
249750.0 [Point(x=0, y=0.0), Point(x=1, y=0.5)]
```

- 類別的方法由 Python 執行，包括 `_replace` 與 `_asdict`。
- 留給 Python：自己定義了 `__eq__`、`__hash__`、`__getitem__` 等的類別、`collections.namedtuple(...)`，以及其他模組的類別。
- `Point` 與 `tuple[int, float]` 是不同的型別，因為 Python 印出來不同。兩者可以互相比較。

函數裡的 `defaultdict` 和 dict 一樣快：

```python
from collections import defaultdict
from fastpy import native

@native
def positions(words: list[str]):
    d: defaultdict[str, list[int]] = defaultdict(list)
    for k, w in enumerate(words): d[w].append(k)
    return d

print(positions(["a", "b", "a"]))
```

```text
defaultdict(<class 'list'>, {'a': [0, 2], 'b': [1]})
```

- 函數可以使用 `d[k]`、`in`、`len`、迴圈和 dict 的方法，也可以回傳 `d`。工廠函數可以是 `int`、`float`、`str`、`bool`、`list`、`set`、`dict`、`tuple`，或內容是常數的 `lambda`。
- 以下由 Python 執行：`defaultdict` 是參數、傳給其他函數、存進物件，或被內部函數使用。

函數裡的 `deque` 當作佇列或堆疊使用時很快：

```python
from collections import deque
from fastpy import native

@native
def steps(n: int) -> int:
    seen = [[False] * n for _ in range(n)]
    q: deque[tuple[int, int, int]] = deque([(0, 0, 0)])
    d = 0
    while q:
        x, y, d = q.popleft()
        for a, b in ((x + 1, y), (x, y + 1)):
            if a < n and b < n and not seen[a][b]:
                seen[a][b] = True
                q.append((a, b, d + 1))
    return d

print(steps(50))
```

```text
98
```

- 可以使用 `append`、`extend`、`popleft`、`pop`、`clear`、`len`、`in`、迴圈和 `while q:`。請把 `x = q.popleft()` 寫成獨立的一行。
- 以下由 Python 執行：`maxlen`、`appendleft`、`rotate`、`q[i]`，以及會離開函數的 `deque`。

`Counter` 的處理方式和 `defaultdict(int)` 相同：

- 可以使用 `c[k] += n`、`c[k]`、dict 的方法、`most_common`、`total`、`elements`，以及 `Counter(x for ...)`。
- 以下由 Python 執行：參數是變數的 `Counter(xs)`、`update`，以及計數器之間的運算。

## 語法

會編譯的：

- `for`、`while`、`if`、`match`、`with`、`try`／`except`／`finally`、`raise … from`、`assert`、`del`、`:=`、`global`、`nonlocal`
- list、set、dict 推導式與產生器運算式，切片、解包、連鎖比較
- 所有種類的參數、預設值、`*args`、`**kwargs`、`f(*xs, **d)`
- 產生器：`yield`、`yield from`、`send`
- 巢狀函數、`lambda`、closure、函數裡的 `import`
- `sorted`、`min`、`max` 與 `xs.sort` 的 `key=`：只有一個參數的 `lambda`、模組裡的函數、`len`、`str`、`abs` 等，或 `d.get`，會直接在原處編譯
- f-string，以及 `str`、`list`、`dict`、`set` 的方法
- `math`、`time`、`random`
- `heapq`：`heappush`、`heappop`、`heapify`、`heappushpop`、`heapreplace`，以及對應的 `_max` 版本

留給 Python 執行、答案相同的：`async` 產生器與推導式、`except*`、t-string、在 closure 上寫 `@native`。設 `FASTPY_VERBOSE=1` 可以看到是哪些函數。

有些語法雖然會編譯，但幾乎不比 CPython 快，因為值必須是 Python 物件：`*args`、把 closure 傳來傳去再呼叫、`send`，以及其他種類的 `key=`：`itemgetter(1)`、有預設值的 `lambda`、從參數傳進來的函數，或 `xs.sort(key=…)` 裡用到別的 list。函數若直接回傳 `sorted(…, key=…)` 的結果，請寫出回傳型別（`-> list[str]`），否則排序會交給 Python。

## 型別從哪裡來

不想寫標註的話，可以讓工具提議，它會印出加上型別的程式：

```bash
python -m fastpy.core.infer script.py
```

型別也可以放在另外的檔案，這樣不用改套件就能編譯它，見[執行程式的幾種方式](running-programs.md#把型別放在另外的檔案)。
