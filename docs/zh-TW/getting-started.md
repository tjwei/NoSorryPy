# 開始使用

[English](../getting-started.md) | **繁體中文**

## 需要什麼

- Linux x86-64。macOS、Windows、ARM 都沒有測過。
- CPython 3.14，一般有 GIL 的版本。
- `gcc`，用來編譯一次小型的 C 執行環境。
- [uv](https://docs.astral.sh/uv/) 或 pip。
- Lean 4：只有想自己檢查證明時才需要。

## 安裝

在 uv 專案裡（先固定版本，因為 uv 可能挑選更新的 Python，那樣就什麼都不會編譯）：

```bash
uv python pin 3.14
```

```bash
uv add git+https://github.com/tjwei/NoSorryPy
```

用 pip（在虛擬環境裡）：

```bash
pip install git+https://github.com/tjwei/NoSorryPy
```

唯一的相依套件是 `llvmlite`，它自帶 LLVM。

## 編譯第一個函數

```python
# collatz.py
from fastpy import native


@native
def longest(limit: int) -> int:
    best = where = 0
    for start in range(1, limit):
        n, steps = start, 0
        while n != 1:
            n = n // 2 if n % 2 == 0 else 3 * n + 1
            steps += 1
        if steps > best:
            best, where = steps, start
    return where


print(longest(300_000))
```

```bash
uv run python collatz.py
```

會印出 `230631`。過程是：

1. 第一次呼叫時檢查型別，並把函數連同它用到的 `@native` 函數一起編譯。
2. 函數裡的 `n`、`steps`、`start` 是機器整數，不是 Python 物件。速度主要來自這裡。
3. 機器碼存了起來，下次執行立刻可用。

**每個參數都要標註。** 區域變數的型別會自動得出；只有空的 list 或 dict 有時需要幫忙：`xs: list[int] = []`。

## 已經有標註的程式

完全不用改。下面這行會編譯模組層級中、參數全部有標註的函數：

```bash
uv run python -m fastpy script.py
```

## 執行前先檢查

```bash
uv run python -m fastpy.core check collatz.py
```

一次列出打錯的名稱、錯誤的參數和不合的型別，不會執行程式。

## 出問題時

**沒有變快。** 看哪些函數留在直譯器：

```bash
FASTPY_VERBOSE=1 uv run python collatz.py
```

像 `[fastpy] interpreting careful: TryStar (line 7)` 這樣的一行，說明是哪個函數、哪個語法不支援。答案仍然正確：那個函數由 Python 執行。

如果全部都編譯了，時間可能花在轉換參數：一般的 Python `list` 每次呼叫都要轉成原生格式。見[速度](performance.md#讓程式更快)。

**`OverflowError: native int overflow`。** 有數字超過 64 位元。改用[精確模式](language.md#精確模式)，會由 Python 從那裡接著算。

**`NotProved`。** 你要求了保證，但編譯器證不出來，訊息會指出是哪一行。見[檢查與證明](checking-and-proving.md)。

**是不是編譯器的錯？** 關掉編譯器再跑一次，比較結果：

```bash
FASTPY_MODE=off uv run python collatz.py
```

答案不同的話，請到 [issue](https://github.com/tjwei/NoSorryPy/issues) 附上函數與參數。已知的差別列在[狀態與限制](status.md#和-python-不同的地方)。

**重新開始。** 編譯結果都在 `~/.cache/fastpy`（在下載的原始碼裡工作時是 `.cache`），隨時可以刪除。

## 接下來

- [語言](language.md)：編譯的函數裡可以寫什麼
- [執行程式的幾種方式](running-programs.md)：編譯整個程式，或整個 Python
