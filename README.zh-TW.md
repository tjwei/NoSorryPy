# NoSorryPy

[English](README.md) | **繁體中文**

### 照常寫 Python，以證明為基底，不必再說 sorry。

**No Sorry** 有兩個意思：

- **證明裡沒有 `sorry`。** 在證明輔助工具 Lean 裡，`sorry` 代表略過沒寫的證明。我們的定理庫裡一個都沒有。
- **不必再說「抱歉，Python 就是這樣」。** Python 寫起來舒服，但有代價：速度慢、型別只像註解、執行緒要輪流跑。我們想留下舒服的部分，把其餘的補起來。

## 核心原理

1. **證明是基底。** 關於你的程式的任何一件事，編譯器要先證明，或在執行時檢查過，才能拿來用。
2. **一切都是同一件事。** 最佳化、型別檢查、編譯模式、執行緒安全不是各自獨立的機制，都是關於程式的敘述：「這兩種迴圈結果相同」、「這個數字放得下」、「這個函數什麼都沒改」。編譯就是找出哪些敘述成立。
3. **不靠僥倖。** 「證不出來」也是一種答案：編譯器會改走較慢但安全的路，或告訴你卡在哪一行。你給的前提也會檢查，不會直接相信。
4. **靠定理成長。** 新的最佳化就是新的定理加上證明，人或 AI 都能寫，由 Lean 檢查，編譯器本身不必改。
5. **仍然是 Python。** 語法、物件、函式庫都相同；沒有編譯的部分由 CPython 執行。

這些是我們建造時遵循的原理，還沒有每個部分都做到：[目前到底證明了什麼](docs/zh-TW/checking-and-proving.md#已證明是什麼意思)。

## 由此得到的結果

- 🚀 **速度直追 C。** 在有型別標註的函數上加 `@native`。官方測速程式的中位數是 C 的 2.7 倍時間，CPython 是 88 倍。
- 🧵 **普通的執行緒，用滿所有核心。** 證明是執行緒安全的函數，執行時不拿 GIL。不必自己加鎖，也不必另外安裝別版的 Python。
- 🛡️ **絕不默默算錯數字。** 原生整數放不下就報錯；改用 `exact`，就和 Python 的大整數一樣。
- 🔎 **型別真的算數。** 標註決定值怎麼存放，編譯器在執行之前就拿它和程式碼核對。

寫起來像這樣：

```python
from fastpy import native          # 目前仍叫 fastpy

@native
def sieve(n: int) -> list[int]:
    flags = [True] * (n + 1)
    primes = []
    for i in range(2, n + 1):
        if flags[i]:
            primes.append(i)
            for j in range(i * i, n + 1, i):
                flags[j] = False
    return primes
```

`sieve(5_000_000)` 從 184 ms 變成 8 ms，只多了 `@native` 這一行。

> **狀態：開發中的研究原型，不要用在正式環境。** 只在一台 Linux x86-64 機器、CPython 3.14 上測過；多執行緒放開 GIL 的部分很新。見[哪些能用、哪些還不行](docs/zh-TW/status.md)。

## 為 AI 時代而做

Python 受歡迎，是因為容易**寫**。當程式由 AI 來寫，這個優勢就變小了；重要的是人仍然**讀**得懂，知道程式在做什麼。

所以我們把工作分開：

- **前面給人看：** 簡短、直白的 Python。
- **後面給機器看：** 沒人喜歡寫的型別和證明。這些可以交給 AI 寫，而且不必信任它，因為每個證明都由 Lean 檢查。

這也補上一個老問題。寫 Python 常要在「清楚但慢」和「快但難看」之間選。只要證明兩者意思相同，就能連起來：**你讀的是清楚的版本，跑的是快的版本。** 例如，檢查每個皇后是否都在不同的斜線上：

```python
from fastpy import native


@native
def safe(cols: list[int]) -> bool:                    # 清楚
    n = len(cols)
    return len(set(cols[i] + i for i in range(n))) == n


@native
def safe_by_hand(cols: list[int]) -> bool:            # 快，但看得出在做什麼嗎？
    seen = 0
    for i in range(len(cols)):
        bit = 1 << (cols[i] + i)
        if seen & bit:
            return False
        seen |= bit
    return True


print(safe([0, 4, 7, 5, 2, 6, 1, 3]), safe_by_hand([0, 4, 7, 5, 2, 6, 1, 3]))
```

| 檢查一百萬次 | `safe` | `safe_by_hand` |
|---|--:|--:|
| CPython 3.14 | 357 ms | 249 ms |
| NoSorryPy | 5.6 ms | 4.8 ms |

定理庫裡有一條定理說：數字彼此靠近時，用位元遮罩數出來的個數和 `len(set(...))` 相同。所以清楚的寫法幾乎不必再付出代價。

第二個例子是記憶體。建一棵樹，看過一遍就丟掉，重複幾千次：

```python
from __future__ import annotations
from fastpy import native


@native
class Node:
    left: Node | None
    right: Node | None


@native
def make(depth: int) -> Node:
    if depth == 0:
        return Node(None, None)
    return Node(make(depth - 1), make(depth - 1))


@native
def check(tree: Node) -> int:
    if tree.left is None:
        return 1
    return 1 + check(tree.left) + check(tree.right)


@native
def trees(n: int, depth: int) -> int:
    total = 0
    for _ in range(n):
        total += check(make(depth))
    return total


print(trees(1000, 4))
```

沒有人想在這裡自己管理記憶體。但是 `make` 只收到一個數字，不可能把節點存到別處；`check` 也只是讀。有一條定理說，這種情況下整棵樹可以一次歸還，不必逐一走訪節點。原始碼一個字都不用改：

| `binarytrees`，同一份原始碼 | 時間 |
|---|--:|
| NoSorryPy，有這個證明之前 | 12.7 ms |
| **NoSorryPy，現在** | **2.2 ms** |
| PyPy 3.11 | 4.4 ms |
| Node.js 22 | 4.9 ms |
| C，每個節點各自 `malloc`、`free` | 8.9 ms |
| CPython 3.14 | 73.5 ms |

（JavaScript 和 C 版用同樣的寫法。如果在 C 裡手動把記憶體整批歸還，仍然比較快，大約 1.2 ms。）

Haskell 也碰過同樣的問題：優雅的定義往往不是最快的。它的主要編譯器 GHC 讓程式設計師寫規則，用一種寫法取代另一種，但不檢查規則是否正確。在這裡，規則要附上證明。

定理庫還很小，目前只對一些寫法有效，不是全部。[有哪些](design/zh-TW/theorems.md)

## 能做什麼

### 讓大量計算的 Python 接近 C 的速度

![21 項官方 pyperformance 的執行時間和 C 相比](docs/images/speed.zh-TW.svg)

每一條是一個官方測速程式。中位數是 C 的 2.7 倍時間；CPython 是 88 倍。這些程式的型別標註由我們的推導工具加上。[全部數字與量測方法](docs/zh-TW/performance.md)

和其他加速的辦法相比：

![12 個小程式的平均執行時間和 C 相比](docs/images/languages.zh-TW.svg)

圖中少了第 13 個程式 `binarytrees`，因為它沒有 Numba 版。[每個程式的數字，以及我們輸在哪裡](docs/zh-TW/performance.md)

**沒有**型別標註的程式也能編譯，但速度和 CPython 差不多。

### 用一般的執行緒就能用到所有核心

編譯器證得出函數是執行緒安全的，就會在執行時放開 GIL，你什麼都不用做：

```python
from concurrent.futures import ThreadPoolExecutor
from fastpy import native

@native
def distance(a: str, b: str) -> int:    # 從 a 改成 b 要幾步
    row = list(range(len(b) + 1))
    for i in range(len(a)):
        last, row[0] = row[0], i + 1
        for j in range(len(b)):
            cost = last if a[i] == b[j] else 1 + min(last, row[j], row[j + 1])
            last, row[j + 1] = row[j + 1], cost
    return row[len(b)]

with ThreadPoolExecutor(8) as pool:
    print(list(pool.map(distance, ["kitten" * 500] * 8, ["sitting" * 430] * 8)))
```

| 8 對字串 | 1 個執行緒 | 8 個執行緒 |
|---|--:|--:|
| NoSorryPy | 67 ms | 10 ms |
| CPython 3.14 | 4,622 ms | 4,616 ms |

![七個程式從 1 個執行緒增加到 8 個快幾倍](docs/images/threads.zh-TW.svg)

不是每個程式都會變快：最後兩個的時間多半花在複製參數，那一步需要 GIL。[執行緒](docs/zh-TW/threads.md)

### 數字太大時給你錯誤，或給你和 Python 完全相同的答案

原生整數是 64 位元。放不下時會拋 `OverflowError`，不會默默給出錯的數字：

```pycon
>>> power(3, 30)
205891132094649
>>> power(3, 50)
OverflowError: native int overflow
```

在模組開頭寫 `__fastpy_exact__ = True`，就會從那一步起改由 Python 用無限大的整數接著算：

```pycon
>>> power(3, 50)
717897987691852588770249
```

### 要求保證

<!-- raises -->
```python
@native(no_side_effect=True)
def clip(xs: list[int], limit: int) -> None:
    for i in range(len(xs)):
        xs[i] = min(xs[i], limit)

clip([5, 50], 10)
```

```text
NotProved: clip: no_side_effect is not proved: ... it changes 'xs', or something in it, which may have existed before the call
```

（沒有副作用這件事證不出來：它改了 `xs`，而 `xs` 在呼叫前就存在。）

其他可以要求的有 `no_python`、`no_gil`、`thread_safe`、`parallel`。證明可以交給 [Lean 4](https://lean-lang.org) 檢查。[檢查與證明](docs/zh-TW/checking-and-proving.md)

### 不執行就找出錯誤

任何 Python 檔案都能用，不需要標註：

```console
$ python -m fastpy.core check wrong.py
wrong.py:5:12: error[attribute]: the module 'math' has no 'pii'
    hint: did you mean 'pi'?
wrong.py:10:20: error[undefined]: 'taxx' is not defined
wrong.py:13:7: error[call]: 'area' takes 1 positional argument, but 2 are given
```

## 怎麼運作

![Python 程式先經過檢查與證明；證得出的變成機器碼，其餘由 CPython 執行](docs/images/how-it-works.zh-TW.svg)

NoSorryPy 在 CPython 3.14 裡面執行：物件相同、函式庫相同，可以只編譯一個函數，也可以編譯整個程式。最佳化時使用一個小型定理庫，例如「這兩種迴圈的結果相同」，由 Lean 檢查。

定理庫裡沒有 `sorry`，**不代表**整個編譯器都驗證過：翻譯成機器碼的部分是測試過，不是證明過。[到底證明了什麼](docs/zh-TW/checking-and-proving.md#已證明是什麼意思)

## 安裝

需要 **Linux x86-64**、**CPython 3.14**、**gcc**，以及 [uv](https://docs.astral.sh/uv/) 或 pip。還沒有放上 PyPI。

加進專案。先固定版本，因為 uv 可能挑選更新的 Python，那樣就什麼都不會編譯：

```bash
uv python pin 3.14
```

```bash
uv add git+https://github.com/tjwei/NoSorryPy
```

或下載原始碼，可以跑例子與測試：

```bash
git clone https://github.com/tjwei/NoSorryPy.git
```

```bash
cd NoSorryPy && uv venv --python 3.14 && uv pip install -e .
```

## 試試看

把第一個例子存成 `primes.py`，結尾加上 `print(len(sieve(5_000_000)))`，然後執行：

```bash
uv run python primes.py
```

第一次執行要幾秒，因為要編譯一個小型的 C 執行環境和你的函數。之後直接使用快取裡的機器碼，位置是 `~/.cache/fastpy`；在下載的原始碼裡工作時則是 `.cache`。

關掉編譯器，和一般的 Python 比較：

```bash
FASTPY_MODE=off uv run python primes.py
```

看哪些函數沒有編譯、原因是什麼：

```bash
FASTPY_VERBOSE=1 uv run python primes.py
```

接著看[開始使用](docs/zh-TW/getting-started.md)。

## 文件

| | |
|---|---|
| [開始使用](docs/zh-TW/getting-started.md) | 安裝、編譯第一個函數、出問題時怎麼辦 |
| [語言](docs/zh-TW/language.md) | 型別、類別、支援的語法、整數、精確模式 |
| [執行程式的幾種方式](docs/zh-TW/running-programs.md) | 單一函數、整個程式、uv 專案、我們自己的 CPython |
| [NumPy 與 buffer](docs/zh-TW/buffers.md) | 不複製，直接使用陣列 |
| [執行緒](docs/zh-TW/threads.md) | 何時放開 GIL、平行迴圈 |
| [檢查與證明](docs/zh-TW/checking-and-proving.md) | 靜態檢查、保證、前提、Lean |
| [速度](docs/zh-TW/performance.md) | 數字，以及怎麼讓程式更快 |
| [狀態與限制](docs/zh-TW/status.md) | 測了什麼、缺什麼、和 Python 有什麼不同 |
| [參考](docs/zh-TW/reference.md) | 指令、裝飾器選項、環境變數 |

為什麼這樣設計、怎麼走到現在：[設計紀錄與歷史](design/README.md)。

## 授權

[Apache License 2.0](LICENSE)。來自 CPython、pyperformance 等專案的部分保留原本的授權，見 [licenses](licenses/README.md)。
