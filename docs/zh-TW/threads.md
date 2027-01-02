# 執行緒

[English](../threads.md) | **繁體中文**

> 很新，屬於實驗性功能：只在一台 x86-64 機器上、最多 8 個執行緒測過。用 `FASTPY_FREE=off` 關閉。

CPython 一次只讓一個執行緒執行，因為它無法知道一段程式會碰到什麼。NoSorryPy 會去看：**證得出函數是執行緒安全的，就在執行時放開 GIL**；證不出來就繼續拿著，一切照舊。你不用為此寫任何東西。

```python
from concurrent.futures import ThreadPoolExecutor
from fastpy import native


@native
def count_words(text: str) -> dict[str, int]:
    found: dict[str, int] = {}
    for word in text.lower().split():
        found[word] = found.get(word, 0) + 1
    return found


with ThreadPoolExecutor(8) as pool:
    for result in pool.map(count_words, ["to be or not to be"] * 2):
        print(result)
```

```text
{'to': 2, 'be': 2, 'or': 1, 'not': 1}
{'to': 2, 'be': 2, 'or': 1, 'not': 1}
```

![七個程式從 1 個執行緒增加到 8 個快幾倍](../images/threads.zh-TW.svg)

## 我的函數是執行緒安全的嗎？

直接問：

```bash
python -m fastpy.core check prog.py --mode thread_safe
```

```text
prog.py:16:1: error[not-proved]: clip: thread_safe is not proved: it changes 'xs', or something in it, which it gets from outside, where another thread may use it as well
prog.py: count: thread_safe is proved
```

或寫在程式裡要求。證不出來時，第一次呼叫會拋 `NotProved`：

```python
from fastpy import native


@native(thread_safe=True)
def count(xs: list[int], limit: int) -> int:
    n = 0
    for x in xs:
        if x < limit:
            n += 1
    return n


print(count([1, 5, 9], 6))
```

```text
2
```

## 函數可以做什麼

| | 可以 |
|---|---|
| 收到 | 數字、`str`、`bytes`、`buffer`，以及由這些組成的 `list`、`dict`、`set`、`frozenset`、`tuple` 和 `@native` 物件（也可以是 `None`），**前提是只讀不改** |
| 建立並修改 | 自己的 `list`、`dict`、`set`（包括 `\|`、`&` 等運算、`update`、`pop` 等方法）、`frozenset`、`tuple`、`str`、`bytes` 和 `@native` 物件；也可以排序、指定切片、用 f-string 或 `%` 格式化 |
| 呼叫 | 遵守同樣規則的其他 `@native` 函數，也可以遞迴 |
| 回傳 | 數字、`str`、`bytes`，以及自己建立的東西；也可以一次回傳幾個，例如 `return total, names` |

還不行、因此會繼續拿著 GIL 的：修改參數、模組變數、`bytearray`、沒有編譯的 `key=`（見[語言](language.md)）、格式字串不固定的 `%`、UTF-8 以外的編碼、沒有型別的函數。

**別的執行緒可能同時在改參數。** 函數看到的仍是某一瞬間的內容：它使用一份在放開 GIL 之前做好的副本。

途中出了問題（例外、數字放不下），就拿回 GIL 從頭再做一次，拋出該有的例外。別人不會察覺，因為那時還沒有任何東西離開過這個函數。

## 什麼時候划算？

只有在有其他執行緒、函數有迴圈或遞迴、而且最近平均超過 0.1 ms 時，才會放開 GIL。

幾乎不會變快的情形：

- **很長的 list 只讀一遍。** 複製與轉換需要 GIL。NumPy 陣列配 `buffer` 不需要轉換。
- **結果裡有大量小物件。** 這些物件要由 Python 建立，各執行緒得輪流。這種函數很快就不再放開 GIL。

只有一個執行緒在工作時，放開 GIL 可能慢 10% 到 25%。

## 平行迴圈

也可以把一個迴圈分給多個核心，不用自己開執行緒：

```python
from fastpy import native


@native(parallel=True)
def collatz(n: int) -> int:
    total = 0
    for i in range(1, n):
        x = i
        while x != 1:
            x = x // 2 if x % 2 == 0 else 3 * x + 1
            total += 1
    return total


print(collatz(100_000))
```

```text
10753712
```

算到兩百萬時，一個核心 306 ms，四個核心 78 ms。

編譯器會證明每一輪都不碰其他輪用到的東西。證不出來就說明原因，例如 `xs[i] = xs[i - 1]`。答案、例外、例外發生後的狀態，都和沒有 `parallel` 時相同。

- 可以：每次加 1 的 `range` 迴圈、list、陣列、buffer、巢狀迴圈、呼叫其他原生函數、整數加總。
- 不行：浮點數加總（順序不同，結果會有微小差別）、建立新物件、改變 list 長度、物件的欄位、`print`、`break`。
- `FASTPY_THREADS=4` 設定執行緒數。`FASTPY_PARALLEL=1` 不用改程式，對所有證得出來的迴圈都這樣做。

## 背後的道理

條件，以及「滿足條件就足夠」的定理，在 [`threads.lean`](../../fastpy/theorems/library/threads.lean)。白話說明、全部量測與測試見[設計紀錄](../../design/zh-TW/threads.md)。
