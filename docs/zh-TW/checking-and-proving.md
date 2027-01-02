# 檢查與證明

[English](../checking-and-proving.md) | **繁體中文**

四件事，由簡單到嚴謹：

1. 不執行就[找出錯誤](#不執行就找出錯誤)
2. [要求保證](#要求保證)，例如「這個函數沒有改到任何東西」
3. [說出前提](#前提你知道而編譯器不知道的事)，讓程式更快
4. [讓 Lean 檢查](#讓-lean-檢查證明)證明，或加入自己的定理

使用編譯器不需要其中任何一項。

## 不執行就找出錯誤

```bash
python -m fastpy.core check wrong.py
```

```text
wrong.py:5:12: error[attribute]: the module 'math' has no 'pii'
    hint: did you mean 'pi'?
wrong.py:10:20: error[undefined]: 'taxx' is not defined
wrong.py:13:7: error[call]: 'area' takes 1 positional argument, but 2 are given
```

任何 Python 檔案都能用，不需要標註。`error` 是執行到那裡一定會錯，`warning` 是可能會錯。它能找到：

- 沒有定義的名稱、可能還沒有值的變數
- 不存在的模組、匯入名稱、屬性
- 太多、太少或名稱不對的參數
- `"a" + 1` 這類運算，以及和標註不符的常數

用到 `fastpy` 的檔案，還會檢查原生程式的型別。加 `--native` 則對所有檔案都這樣檢查，`--json` 把結果給其他工具使用。

不知道物件的型別時，就無法判斷屬性對不對。這是最大的缺口。

## 要求保證

| 名稱 | 意思 |
|---|---|
| `no_side_effect` | 呼叫前就存在的東西，呼叫後都沒有變 |
| `no_python` | 沒有執行任何 Python 程式碼 |
| `no_gil` | 只要沒有拋出例外，就不碰任何 Python 物件 |
| `known_types` | 每個值的型別都已知 |
| `thread_safe` | 呼叫期間可以放開 GIL，見[執行緒](threads.md) |
| `parallel` | 至少一個迴圈分給多個核心，見[執行緒](threads.md#平行迴圈) |
| `consistent` | 函數的前提彼此不矛盾 |

**寫在程式裡**，對整個函數：

<!-- raises -->
```python
from fastpy import native


@native(no_side_effect=True)
def clip(xs: list[int], limit: int) -> None:
    for i in range(len(xs)):
        xs[i] = min(xs[i], limit)


clip([5, 50], 10)
```

```text
... it changes 'xs', or something in it, which may have existed before the call
```

或只對某幾行：

```python
from fastpy import native, no_gil


@native
def checksum(xs: list[int], name: str) -> int:
    title = name.title()
    with no_gil:                           # 只要求這幾行
        n = 0
        for i in range(len(xs)):
            n ^= xs[i]
    return n + len(title)


print(checksum([1, 2], "ab"))
```

```text
5
```

**在命令列**，不用改程式：

```bash
python -m fastpy.core check prog.py --mode no_side_effect,no_python
```

```bash
python -m fastpy.core check prog.py --mode no_gil --only count --lines 10-24
```

編譯器不會只相信你說的。它會證明，或指出卡在哪一行。「證不出來」不等於「不成立」，有些正確的敘述超出它的能力。

## 前提：你知道而編譯器不知道的事

```python
from fastpy import native


@native(assume="0 <= n <= 1000000 and 0 <= k <= 1000")
def weighted(n: int, k: int) -> int:
    s = 0
    for i in range(n):
        s += i * k
    return s


print(weighted(1000, 3), weighted(2_000_000, 3))
```

```text
1498500 5999997000000
```

有了前提，迴圈裡的數字不可能溢位，處理器就能一次做好幾輪。**前提永遠不會改變答案。** 每次呼叫開始時會先測試；不成立時（例如這裡的第二次呼叫）就執行一般的版本。

函數開頭的 `assert` 也這樣使用，但不成立時照常拋 `AssertionError`。

- 可以寫 `int` 參數、`len(...)`、常數、`+ - * // %`、比較、`and`、`or`、`not`，以及 `all(0 <= x < 10 for x in xs)`。
- 互相矛盾的前提會被指出來：`these premises contradict each other: n > 20, n <= 10`。
- 常見的收穫：加總和相乘的迴圈快 2 到 10 倍，其他的很少。

也可以讓編譯器自己找有用的前提。它會**把你的程式執行一次**，並實際量測每個建議：

```bash
python -m fastpy.core suggest prog.py 參數
```

`suggest --write` 會直接寫進檔案。

## 讓 Lean 檢查證明

[Lean 4](https://lean-lang.org) 是證明輔助工具。用 [elan](https://github.com/leanprover/elan) 安裝之後：

```bash
python -m fastpy.core check prog.py --mode thread_safe --only count --lean
```

```text
prog.py: count: thread_safe is proved, accepted by Lean
```

最佳化背後的通用定理在 [`fastpy/theorems/library`](../../fastpy/theorems/library)。列出它們，以及全部重新檢查：

```bash
python -m fastpy.theorems
```

```bash
python -m fastpy.theorems check
```

### 加一條定理，多一種最佳化

每條規則是兩個檔案。一個用 Python 寫明什麼可以換成什麼：

<!-- fragment -->
```python
"""0 + 1 + ... + (n - 1)"""

def before(n: int) -> int:
    return sum(range(n))

def after(n: int) -> int:
    if n <= 0:
        return 0
    if n % 2 == 0:
        return n // 2 * (n - 1)
    return (n - 1) // 2 * n
```

另一個是 Lean 的證明。要證明的敘述由 Python 的內容產生，所以不會不小心證成別的東西。Lean 接受、而且實際量測也比較快，編譯器就會使用它，編譯器本身不用改。

關於編譯階段的定理都有前提；如果沒有任何程式滿足前提，定理雖然成立，卻什麼也沒說。所以每一條都要附上第二個證明 `possible`：一個滿足全部前提的程式。沒有它就不發證書。做法見[定理庫](../../design/zh-TW/theorems.md)。

## 「已證明」是什麼意思

Lean 檢查的是關於中間語言**模型**的定理，以及編譯器為你的函數列出的表符合定理的條件。

沒有證明、以測試支持的部分：

- 那張表正確描述了你的函數
- 從 Python 到中間語言的翻譯
- LLVM 翻譯成機器碼，以及 C 寫的執行環境
- CPython 本身

所以「已證明」比「測試過」強很多，但弱於「整個編譯器都驗證過」。還沒證明的猜想另外存放，除非設 `FASTPY_CONJECTURES=1`，否則不使用。
