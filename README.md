# NoSorryPy：搭配證明系統的 Python 編譯器（開發中）

> **開發中的研究原型，還不完整，不要用在正式環境。** 只在一台 Linux x86-64 機器、CPython 3.14 上測過；多執行緒放開 GIL 的部分很新，測試範圍有限。測了什麼、沒測什麼，見[開發狀態與測試範圍](docs/status.md)。
>
> **Work in progress, not ready for production.** NoSorryPy is a Python superset with native ints and a compiler (LLVM) whose optimisations rest on statements that are proved, partly checked by Lean. It has only been tested on one Linux x86-64 machine with CPython 3.14. Running threads without the GIL is new and only lightly tested. See [status and test coverage](docs/status.md) (in Chinese, like the rest of the documentation).

名字來自 Lean 的 `sorry`（跳過證明的記號）。我們的定理庫裡沒有 `sorry`；還沒證明的猜想會另外標明，預設不使用。這不代表整個編譯器都已證明，範圍見[開發狀態與測試範圍](docs/status.md#證明保證到哪裡)。程式裡的模組目前仍叫 `fastpy`（`from fastpy import native`）。

跑在 CPython 3.14 上。流程是 AST → 型別推導與檢查 → 中間語言 → LLVM → 載入同一個行程；新流程不支援的寫法由較早的流程（產生 C，用 `gcc` 編譯）或 Python 執行。

```bash
git clone https://github.com/tjwei/NoSorryPy.git && cd NoSorryPy
uv venv --python 3.14 && uv pip install -e .
```

需要 Linux x86-64 與 `gcc`；核對證明另需 Lean 4。

**程式碼就是普通 Python 加標準型別標註**，同一份檔案可直接在 CPython 或 PyPy 上執行（`FASTPY_MODE=off`）。

```python
from fastpy import native

@native
def sieve(n: int) -> list[int]:
    flags = [True] * (n + 1)              # 沒標註，自動推成原生 list
    primes = []
    for i in range(2, n + 1):             # i 是機器整數
        if flags[i]:
            primes.append(i)
            for j in range(i * i, n + 1, i):
                flags[j] = False
    return primes
```

已經有標註的程式可以完全不改：`python -m fastpy script.py` 會編譯所有參數都有標註的模組層級函式。

## 語言

`@native` 用在函式或 class 上。在裡面：

| 寫法 | 意義 |
|---|---|
| `int`、`float`、`bool` | 機器型別 `i64`、`f64`、1 byte；迴圈的 `range` 變數也是 `i64` |
| `list[int/float/bool]`、`dict[int, V]` | 原生儲存；`[]`、`[0] * n`、comprehension、`{}` 都直接產生原生容器 |
| 其他 `list[T]`（含 `list[list[int]]` 的外層） | 一般 Python list，元素取出時檢查型別 |
| `tuple[int, float]`、`tuple[int, ...]`（任意長度，取出時檢查）、`X \| None`、`A \| B`、`Iterator[T]` | 純量 tuple 是 C struct；其餘是 Python 物件，使用時檢查 |
| 沒標註的區域 list | 元素是數字且不會流出編譯後的程式碼時，自動使用原生儲存 |
| `class` | 固定欄位，標註的欄位以原生值存放 |

需要更細的控制時可用 `i32 u8 u64`、`nlist[T]`、`ndict[K, V]`；`@jit` 則保留 Python 的無限精度 int。

- `int` 溢位會丟 `OverflowError`，不會默默給出不同的值。mod 2^k 運算照 Python 慣例寫 `(a * b + c) & MASK`，不會溢位也不需檢查。
- 外部傳進普通 `list`／`dict` 時會轉成原生儲存，改動再寫回原物件。參數可能被保留（存進別處）、元素型別不符，或轉換比執行還貴時，改用直譯執行，結果不變。
- 需要轉換的物件若在執行途中可能被別的程式看到或改掉（函數裡呼叫了未編譯的普通函數等），這次呼叫也由 Python 執行。`print`、`time`、`math`、`bisect` 與對全域 list 的 `append` 不算。想避免轉換，讓 list 由 `@native` 函數建立即可。
- `list[int] | None` 參數同樣收普通 list。

### 支援的語法

generator、`with`、`try/finally`、`staticmethod`／`classmethod`、`super()`，以及：

- 所有參數種類：`*args`、`**kwargs`、keyword-only、positional-only、預設值；呼叫端的 `*`／`**` 展開。
- 巢狀函式、lambda、closure、`nonlocal`、generator expression。只被直接呼叫的巢狀函式不建立物件，被共用的變數仍以原生值存放。
- `match` 的所有模式；寫在較大運算式裡的 `yield`；`async def`、`await`、`async with`、`async for`。
- 區域 `import`、`del`、`raise ... from`、`:=`、星號指派、set／dict comprehension、泛型 `def f[T](...)`。

下列寫法會讓該函式退回直譯，答案不變（`FASTPY_VERBOSE=1` 列出原因）：async generator、async comprehension、`async for ... else`、`except*`、t-string、函式內的 `type X = ...`、`while (yield ...)` 的 `else` 裡有 `break`／`continue`、用到「之後才賦值的變數」的巢狀 class，以及對 closure 本身加 `@native`。巢狀 class 的方法一律直譯。

各語法的速度（ms，`benchmarks/syntax_bench.py`，三者答案相同）：

| | CPython | fastpy | 對 CPython | PyPy |
|---|--:|--:|--:|--:|
| 巢狀函式 + `nonlocal` | 48.8 | 0.42 | 116.4x | 1.03 |
| closure 當成值傳回後呼叫 | 43.5 | 13.65 | 3.2x | 1.21 |
| `sum(... for ...)` | 32.2 | 0.43 | 75.1x | 2.69 |
| `all(... for ...)` | 25.9 | 1.12 | 23.1x | 5.04 |
| `sort(key=lambda ...)` 傳回 tuple | 21.5 | 19.41 | 1.1x | 87.84 |
| `match` 整數 | 37.8 | 0.54 | 69.5x | 1.42 |
| `match` tuple | 65.4 | 0.53 | 123.6x | 1.61 |
| 巢狀函式的 `*args` | 48.4 | 38.51 | 1.3x | 0.42 |
| keyword-only 參數 | 51.0 | 0.43 | 117.7x | 0.62 |
| 運算式裡的 `yield` | 26.2 | 14.80 | 1.8x | 2.87 |

慢的四項都是因為值仍要包成 Python 物件：`*args` 的 tuple、closure 物件的呼叫、排序鍵、`send` 的值。

## 結果：執行時間是 C 的幾倍（越小越好）

45 個程式，其中 43 個有同演算法的手寫 C（`gcc -O2`），答案全部相符。**43 題都在 C 的 3 倍以內，約 40 題在 2 倍以內**（有幾題在邊界上，各次量測為 39–42 題；幾何平均 1.23–1.32）。
相對 CPython 3.14，45 題幾何平均快 26.1 倍（PyPy 12.2 倍），逐題見 `benchmarks/results/summary.md`。

「Python int」是同一個編譯器、同一份程式、同樣的原生 list，只讓 int（含迴圈 index）維持 Python 語意。

| benchmark | native int | Python int | PyPy |
|---|--:|--:|--:|
| life | 2.60 | 26.98 | 7.17 |
| wordcount | 1.98 | 1.70 | 3.59 |
| kmp | 1.93 | 3.45 | 2.00 |
| levenshtein | 1.91 | 8.39 | 6.38 |
| bfs | 1.74 | 4.00 | 5.94 |
| floyd | 1.71 | 5.66 | 2.05 |
| linkedlist | 1.71 | 1.92 | 0.56 |
| kmer | 1.62 | 2.15 | 1.89 |
| sparse | 1.60 | 6.27 | 10.47 |
| bst | 1.57 | 1.35 | 1.77 |
| matchain | 1.57 | 14.23 | 12.48 |
| lu | 1.47 | 4.23 | 2.40 |
| matmul | 1.40 | 8.78 | 2.00 |
| nqueens | 1.39 | 3.41 | 9.61 |
| binarytrees | 1.34 | 1.33 | 0.47 |
| nbody | 1.33 | 1.51 | 2.97 |
| float | 1.28 | 1.16 | 1.53 |
| unionfind | 1.27 | 2.79 | 3.35 |
| quicksort | 1.26 | 1.84 | 1.80 |
| mergesort | 1.26 | 1.91 | 2.62 |
| dijkstra | 1.26 | 3.18 | 2.72 |
| collatz | 1.26 | 2.32 | 1.75 |
| knapsack | 1.25 | 11.73 | 3.23 |
| nsieve | 1.20 | 2.42 | 6.87 |
| raytrace | 1.20 | 1.25 | 2.45 |
| sor | 1.19 | 3.68 | 2.30 |
| intdot | 1.18 | 10.19 | 2.57 |
| sudoku | 1.17 | 7.91 | 2.43 |
| triad | 1.14 | 4.87 | 2.65 |
| montecarlo | 1.13 | 2.67 | 2.18 |
| conv | 1.12 | 7.16 | 2.74 |
| mandelbrot | 1.12 | 1.03 | 1.20 |
| fannkuch | 1.12 | 2.54 | 2.41 |
| spectral | 1.10 | 5.59 | 2.96 |
| hash | 1.07 | 233.47 | 86.54 |
| crc32 | 1.07 | 1.46 | 1.07 |
| gcd | 1.05 | 1.16 | 2.11 |
| lis | 0.96 | 1.57 | 1.43 |
| fft | 0.95 | 3.37 | 2.43 |
| dictsum | 0.82 | 0.95 | 1.20 |
| heapsort | 0.74 | 2.50 | 1.42 |
| fib | 0.72 | 2.28 | 3.97 |
| lcs | 0.58 | 10.77 | 3.85 |
| **幾何平均** | **1.26** | **3.57** | **2.79** |

45 個檔案共 1,392 行，相對一般 Python 只多了 81 個 `@native`／`@jit`、型別標註，以及區域變數標註 29 處；只有 hash 用到 fastpy 專屬型別（`u64`）。

fastpy 產生的 C 用 `-O2` 加上較積極的內聯設定，參考 C 用純 `-O2`。

## 官方 pyperformance

pyperformance 1.14.0。CPython 3.14 與 PyPy 3.11 跑官方原始程式；fastpy 跑同一份程式加上標註的版本（`benchmarks/pyperf/ported`），答案與原版相同。單位 ms，倍數越大越好。

| benchmark | CPython ms | PyPy ms | fastpy ms | 對 CPython | 對 PyPy |
|---|--:|--:|--:|--:|--:|
| scimark_sor | 55.5 | 0.444 | 0.417 | 132.97 | 1.06 |
| scimark_fft | 132 | 2.58 | 1.04 | 127.42 | 2.49 |
| scimark_sparse_mat_mult | 1.87 | 0.0405 | 0.0161 | 116.38 | 2.52 |
| scimark_lu | 42.5 | 0.455 | 0.527 | 80.64 | 0.86 |
| spectral_norm | 50.2 | 1.89 | 0.726 | 69.06 | 2.6 |
| quadtree_nbody | 419 | 78.2 | 12.4 | 33.69 | 6.28 |
| richards_super | 24 | 0.788 | 0.855 | 28.12 | 0.92 |
| scimark_monte_carlo | 28.5 | 1.61 | 1.06 | 26.78 | 1.51 |
| richards | 20.5 | 0.737 | 0.802 | 25.55 | 0.92 |
| raytrace | 137 | 5.3 | 8.21 | 16.72 | 0.65 |
| nbody | 47.2 | 5.16 | 3.34 | 14.11 | 1.54 |
| chaos | 27.8 | 2.66 | 2.34 | 11.86 | 1.13 |
| float | 35.3 | 7.99 | 3.2 | 11.03 | 2.5 |
| hexiom | 2.78 | 0.752 | 0.305 | 9.11 | 2.47 |
| deltablue | 1.44 | 0.138 | 0.17 | 8.5 | 0.81 |
| fannkuch | 189 | 46.4 | 33.8 | 5.59 | 1.37 |
| go | 62.7 | 39.9 | 11.3 | 5.53 | 3.52 |
| nqueens | 42.8 | 12.3 | 12.1 | 3.52 | 1.02 |
| generators | 19.7 | 15.6 | 9.49 | 2.08 | 1.65 |
| meteor_contest | 56.7 | 28.6 | 52.3 | 1.08 | 0.55 |
| pidigits | 124 | 102 | 124 | 1.0 | 0.83 |
| **幾何平均** | | | | **14.9** (21) | **1.45** (21) |

PyPy 對 CPython 在這 21 項是 10.3 倍。fastpy 有 14 項快過 PyPy，7 項較慢。

- **範圍：** 只移植了 17 個純 Python 程式（21 項），是挑過的，不代表整套。CPython 基準共 124 項；其餘多半是 C 函式庫、async、樣板引擎、啟動時間，fastpy 沒有加速它們。`asyncio_tcp` 因本機連接埠被占用而沒量到。
- **公平性：** PyPy 沒有標註可用；fastpy 的數字不含第一次的 gcc 編譯時間。
- **修改量：** 3,809 行裡新增或改動 634 行（17%），絕大多數是型別標註。例外是 scimark：`array('d')` 改成 list，`ArrayList` 不再繼承 `Array2D`，`indexes` 因此重複了一份。
- **這張表裡沒有加速的：** pidigits（大整數）與 meteor_contest（`frozenset`）。這是量表當時的缺口，不是極限；之後已補上，見 [與 C 的對照](docs/untyped-experiment.md)。
- **輸 PyPy 的主因：** 物件配置與 refcount。raytrace 仍要為每條光線配置 tuple 和 list（`Ray`、`Point` 已不必，見[定理庫](docs/theorems.md)的 `lend`）；richards、deltablue 則是在 list 之間搬動長壽物件。

## 與 CPython 自己的 JIT 比較

同樣 21 項，CPython 跑官方程式，`PYTHON_JIT=0`／`1` 在同一核心上先後執行；倍數是幾何平均。

| | JIT 對自己的直譯器 | 變快／變慢（超過 2%） | fastpy 對它的 JIT |
|---|--:|--:|--:|
| 3.14.4（系統，gcc） | 0.97 | 3／9 | 14.9 |
| 3.15.3（uv 發行版，clang） | 1.14 | 16／3 | 13.2 |

3.15 的 JIT 在 richards 快 1.7 倍、scimark_lu 1.4 倍，generators 慢 11%。PyPy 是 3.15 JIT 的 9.1 倍快。
fastpy 需要標註、時間不含 gcc 編譯；兩版 CPython 的編譯器不同，所以跨版本的差異不全是版本造成的。
逐題見 `benchmarks/pyperf/jit_results.md`，重跑：`jit.sh`、`jit.sh <3.15 的 python> _315`，再跑 `jit_table.py`（都在 `benchmarks/pyperf`）。

## 小方法與物件

1. **內聯。** 直線式的小方法（可含只賦值一次的區域變數、選擇回傳值的 `if`、`raise`、寫欄位）在呼叫點展開，並依該處的引數型別特化。`A[i][j]` 展開 `ArrayList.__getitem__` 之後，`isinstance(idx, tuple)` 在編譯時就有答案，不必標註 `idx`。
2. **借用參考。** 從欄位、list 或模組變數讀出的物件，若用完之前沒有程式碼可能釋放它，就不增減 refcount。
3. **欄位拆成區域變數。** 沒有離開函式、只被存取欄位的新物件不配置記憶體。
4. **`"v%d" % i` 與簡單的 f-string** 直接組字串，不經過 CPython 的格式化。

關掉其中一項的時間（ms，同機平行量測，差距在 10% 上下的視為雜訊）：

| | 全開 | 不內聯 | 不借用 | 不拆欄位 |
|---|--:|--:|--:|--:|
| scimark_lu（10 輪） | 6.7 | 14.6 | 16.8 | 5.2 |
| scimark_sor | 0.44 | 0.73 | 0.39 | 0.39 |
| raytrace | 8.8 | 11.4 | 8.3 | 9.9 |
| quadtree_nbody | 14.4 | 15.0 | 20.7 | 15.0 |
| hexiom | 0.32 | 0.34 | 0.49 | 0.28 |
| deltablue | 0.096 | 0.089 | 0.101 | 0.087 |

deltablue 的進步來自第 4 項，與內聯無關：它原本約一半時間花在 `"v%i" % i`。

## native int 是關鍵

只把 int 換回 Python 語意，就從 C 的 1.26 倍變成 3.57 倍時間（差 2.8 倍；不計 hash 為 2.5 倍），陣列迴圈平均差 5.6 倍。
比較兩邊的 LLVM IR（`benchmarks/ir.py`），差距幾乎都在迴圈裡。index 是機器整數時，編譯器才能：

1. **進迴圈前一次證明範圍。** `for i in range(lo, hi)` 中的 `a[i+c]`、`m[k][i]`，先測兩端點，之後整個迴圈不用邊界檢查；不成立就走有檢查的版本。
2. **消掉 index 運算的溢位檢查。** 範圍已知，`(i+j)*(i+j+1)` 就不可能溢位；小函式會內聯，讓範圍傳進去。
3. **把 list 的長度、資料指標和二維 list 的 row 移到迴圈外**，不再每次重讀、計數、檢查型別。
4. **向量化。** 迴圈裡沒有例外出口之後，gcc 才做得到。

這些步驟在第一階段把 C 的 1.58 倍降到 1.23 倍（spectral 2.9 → 1.0、matchain 3.8 → 1.6、conv 2.4 → 1.2）。

更正：本文件先前的版本說「純量 int 換成 i64 平均只快約 1.2 倍」。那個拆法的前一步已含 63 位元 tagged int，
容器裡又仍是 Python 物件，因此低估了 native int，不應引用（舊資料在 `benchmarks/results/stage1/`）。

## 改寫的 stdlib（`fastpy/stdlib`）

與 CPython 隨機比對 1,500 輪，結果相同。

| 函式 | 加速 | 為何可用 i64 |
|---|--:|---|
| `difflib.SequenceMatcher` | 5–17 倍 | 全部是索引 |
| `base64.b85encode / b85decode` | 9／22 倍 | 32 位元區塊 |
| `heapq`（`nlist[i64]` 版，對 C 版 `_heapq`） | 2.5 倍 | 兩個版本，依容器型別選擇 |

## 新編譯流程 `fastpy/core`

原本的編譯器一邊推斷型別一邊產生 C。新流程分成獨立的階段，目標是同一份程式能 JIT、AOT 與靜態檢查：

```
原始碼 → check.py（型別檢查，一次列出所有錯誤）→ lower.py → IR（ir.py）→ passes.py → LLVM（be_llvm.py）或 C（be_c.py）
```

- **語意定在 IR**：哪個運算會溢位、索引何時檢查、引用計數何時增減，都是 IR 指令；backend 只逐條翻譯。
- **Python 特有的最佳化在 IR 上做一次**：整數範圍分析（證明不會溢位就去掉檢查）、迴圈前先檢查索引範圍（含 `m[r][i]`）。
- LLVM 走 llvmlite，在同一個行程內編譯；C backend 用來對照與除錯。執行時函式在 `rt_core.c`。

目前支援：`int`（64 位元）、`float`、`bool`、`str`、`bytes`、`tuple`、`list`、`dict`、`set`、`T | None`、`@native` class（繼承、method、特殊方法）、`buffer[...]`、list/set/dict comprehension、切片、關鍵字參數、f-string、`math`。這些型別可以在同一個函式裡混用。

模組變數可以讀取，也可以用 `global` 修改（要在模組裡標註型別，數字與字串常數除外）；函式可以當成值傳遞，型別寫成 `Callable[[int], int]`；`push = xs.append` 這種 method 別名會直接呼叫。`object` 型別可放任意物件，但只能傳遞、印出、判斷真假或 `is None`。`random` 與 `time` 的常用函式可直接呼叫（清單是 `check.py` 的 `EXTERN`），速度和 Python 呼叫相同。

**`@native` 預設先走這個流程。** 編譯不了的函式自動交給舊編譯器，結果相同；`FASTPY_CORE=0` 可完全改用舊編譯器，`fastpy.core.units.why` 記錄每個函式被留下的原因。編譯結果存在 `.cache/core`（有 `buffer` 參數的函式除外）。

還要靠舊編譯器的：`[*a]`、`{**d}` 這類展開、generator、巢狀函式、u64 等指定寬度的純量、大整數，以及沒有標註參數的函式。這些補完之後舊編譯器才能移除。沒有標註的程式走下一節的物件模式。

```
python3 -m fastpy.core check FILE [--json]      # 不執行，列出所有錯誤
python3 -m fastpy.core ir|llvm|llvm-opt|c FILE  # 看各階段的結果
python3 tests/test_core.py                      # 單元測試
python3 tests/fuzz_core.py 0 10                 # 隨機程式：LLVM -O2、LLVM -O0、C 與 CPython 對照
python3 tests/fuzz_core.py 0 200 1              # 同上，專測迴圈邊界
python3 tests/test_core_objects.py              # str、tuple、dict、set、class
python3 tests/fuzz_containers.py 0 5            # 隨機程式：容器與 class，對照 CPython 並檢查洩漏
python3 tests/fuzz_ranges.py 0 200              # 範圍分析：數值取在 64 位元邊界附近
python3 benchmarks/both.py                      # 速度：舊編譯器、新流程、C
```

45 題的答案都正確。有 C 對照的 43 題，幾何平均執行時間：

| | 對 C |
|---|--:|
| 舊編譯器（gcc） | 1.27 |
| 新流程（LLVM） | 1.19 |

新流程的時間是舊編譯器的 0.94 倍。變快最多的是 `triad`、`sor`、`lu`（約 0.5 倍）；變慢最多的是 `raytrace`、`richards`（1.41 倍）、`lcs`（1.33 倍）。與 C 差距最大的是 `bfs`、`life`（2.6 倍）。

### buffer：直接讀寫別人的記憶體

`buffer[T]`、`buffer[T, 維度]` 是參數型別，可接受任何支援 buffer protocol 的物件：`bytes`、`bytearray`、`array.array`、`memoryview`、`mmap`、ctypes 陣列、NumPy 陣列。資料不複製，寫入會直接出現在原物件。

```python
from fastpy import native, buffer, u8, f32

@native
def threshold(img: buffer[f32, 2], out: buffer[u8, 2], limit: float = 0.5):
    h, w = img.shape
    for y in range(h):
        for x in range(w):
            out[y, x] = 255 if img[y, x] > limit else 0
```

- `T`：`i8 u8 i16 u16 i32 u32 i64 u64 f32 f64`、`int`（=i64）、`float`（=f64）、`bool`；1 到 4 維。讀出來是 64 位元 `int` 或 `float`，計算規則與其他 native 程式相同。
- 可用：`b[i]`、`b[i, j]`、賦值與 `+=`、`len(b)`、`b.shape`、一維的 `for x in b` 與 `b[lo:hi]`（同一塊記憶體的 view）、傳給其他 `@native` 函式。
- 語意照 `memoryview`：索引超出範圍是 `IndexError`，放不下的值是 `ValueError`，不會默默截斷。型別或維度不合、把唯讀物件傳給會寫入的函式，在函式開始前就報 `TypeError`／`ValueError`。
- 有間隔的資料（轉置、`a[::2]`、反向）第一次出現時另外編譯一份；連續的資料不受影響。
- 能證明不會出錯的檢查會去掉；範圍檢查與加總的溢位檢查盡量移到迴圈前，迴圈因此能向量化。
- 不改原始碼也可以：在 `.pyi` 型別檔裡寫 `buffer[...]`，例：`fastpy/hints/chardet/_kernel.pyi`。
- 編譯不了的函式會改用直譯器執行，並以 `RuntimeWarning` 說明原因（`FASTPY_STRICT=1` 則直接報錯）。

`benchmarks/buffer_bench.py`（毫秒；C 為 gcc）：

| | Python | NumPy | buffer | C -O2 | C -O3 本機指令 |
|---|--:|--:|--:|--:|--:|
| 位元組加總 | 1.63 | 0.046 | 0.004 | 0.039 | 0.011 |
| 查表內積 | 7.10 | 0.235 | 0.107 | 0.072 | 0.072 |
| CRC-32 | 11.9 | - | 0.311 | 0.311 | 0.312 |
| 彩色轉灰階 | 8.12 | 0.214 | 0.036 | 0.043 | 0.008 |
| 模糊（f32） | 15.2 | 0.116 | 0.017 | 0.094 | 0.020 |
| 矩陣乘法 | 82.8 | 0.011（BLAS） | 0.425 | 0.480 | 0.481 |
| 最近點對 | 39.1 | - | 0.178 | 0.196 | 0.194 |
| 直方圖 | 5.79 | 0.187 | 0.067 | 0.043 | 0.043 |
| 誤差擴散（f32） | 31.6 | - | 0.482 | 0.920 | 0.914 |

幾何平均比 Python 快 157 倍，時間是較快 C 版本的 1.02 倍。這裡的 buffer 用本機 CPU 指令；「Python」一欄走訪的是 `memoryview`。

限制：不能回傳 buffer 或放進 list，輸出陣列要由呼叫者準備；沒有帶間隔的切片、切片賦值、`a[i]` 取一列；方法不行，只能是模組層級的函式；這類函式的機器碼沒有存檔，每次啟動重新編譯。用純 Python 執行同一份程式時，NumPy 的小整數運算會自己繞回，要一致請傳 `memoryview(a)`。

測試：`tests/test_buffers.py`、`tests/fuzz_buffers.py`（以 CPython 的 `memoryview` 為標準答案）。

## 執行一般 Python 程式（物件模式）

沒有型別標註的程式與套件也能編譯：每個模組在匯入時整個編成機器碼，標準函式庫與第三方套件都一樣，原始碼不用改。

```
python3 -m fastpy.core run script.py [參數]          # 編譯後執行；第一次較慢，之後用快取
python3 -m fastpy.core run -m yt_dlp --version
python3 -m fastpy.core build -j 4 stdlib numpy app/  # 事先編譯並最佳化
```

- **語意由 CPython 決定**：`dyn.py` 讀 CPython 編譯出的 bytecode 轉成 IR，`be_dyn.py` 產生 LLVM，`rt_py.c` 是執行時函式與載入器。函式使用真正的 interpreter frame，所以 traceback、`locals()`、`sys._getframe`、warnings、logging 都照常。
- **留給直譯器執行**：generator／coroutine、模組與類別本體、`except*`、t-string、超過 40 KB bytecode 的函式；開啟 `sys.settrace`、profile 或 monitoring 時也改由直譯器執行。
- 有快取時不載入 LLVM。快取在 `.cache/dyn`（可用 `FASTPY_CACHE` 改）。整個 `.cache` 超過 1000 MB（`FASTPY_CACHE_MB`）時，丟掉最久沒用的。
- `FASTPY_SKIP=a,b` 不編譯這些套件、`FASTPY_ONLY=a,b` 只編譯這些、`FASTPY_REPORT=1` 結束時列出編了什麼、`FASTPY_LEVEL=1` 即時編譯時就全部最佳化、`FASTPY_OFTEN=次數` 用到這麼多次的函式下次載入時才最佳化（預設 200000，0 是不用；見[自己的 CPython](docs/own-cpython.md)）、`FASTPY_STRICT=1` 編譯失敗就報錯（預設改用直譯器）。

### 型別放在另外的檔案

`fastpy/hints/套件/模組.pyi`（或 `FASTPY_HINTS` 指定的目錄）是一般的 stub 檔。參數全部有標註的函式會用原生型別編譯，套件本身不動。例：`hints/yt_dlp/aes.pyi`。這一步目前由舊編譯器（`@native`，產生 C）負責。

### 相容性

同一個程式分別由直譯器與編譯後執行，比對輸出或逐項測試結果（CPython 3.14.4）：

| 對象 | 結果 |
|---|---|
| CPython 官方測試（PyPy 附的 3.11 版，495 個模組） | 29,807 項相同（其中 25,467 項通過，其餘在兩邊同樣略過或失敗），7 項不同 |
| numpy（lib、core 大部分、ma、linalg、random） | 32,431 項通過，兩邊相同 |
| numexpr／pandas（部分）／matplotlib（部分）／Tornado／SymPy（部分）／joblib（部分）／mpmath／netaddr | 6,038／4,426／2,926／1,187／835／686／338／343 項通過，兩邊相同（失敗的測試也相同） |
| yt-dlp 下載、轉檔、寫中繼資料 | 記錄與檔案逐位元相同 |
| MkDocs、matplotlib、Tornado、pip、pydoc、openpyxl、fontTools、Babel、NLTK、Numba、requests、SymPy、pandas、SciPy、Jinja2 等 | 輸出相同 |

495 個官方測試模組中有 82 個在兩邊都沒有跑起來（多半測 3.14 已移除的功能，或缺少模組、平台不符）。
剩下的差異都與除錯工具有關：`bdb` 看得到匯入掛鉤的 frame、`_testcapi` 的 C 層 settrace、`cProfile` 的一種錯誤路徑。
Django 6.1.4 的 19,749 項測試結果相同，見[自己的 CPython](docs/own-cpython.md)。

**PyPI 熱門套件**（下載榜前 300 名中附測試的，加上 networkx、scikit-learn、IPython、Jupyter 等；CPython 3.14.4，封閉網路）：

- 213 個套件、487,595 項測試逐項比對，462,110 項在兩邊都通過，其餘在兩邊同樣略過或失敗（多半缺網路、資料庫或測試用套件）。逐套結果見 `tests/compat/PACKAGES.md`；較大的套件有時間上限，只比對到時限內跑完的部分。
- 只有 3 項不同，都是套件測試本身帶隨機性，純直譯器重跑也會變：`rich` 2 項（pygments 走訪以記憶體位址排序的 set）、`h2` 1 項（隨機測資碰到套件的邊界錯誤）。
- PyTorch 2.11（CPU）自己的測試，部分檔案：`test_nn`、`test_autograd`、`test_torch`、`test_optim`、`test_fx` 等 9 個，7,252 項比對，5,619 項兩邊通過，0 項不同。
- `tests/compat/apps/`：FastAPI＋uvicorn＋SQLAlchemy＋WebSocket、redis-py、networkx＋rich、pandas＋scikit-learn＋plotly、IPython＋Jupyter 核心＋nbconvert、Gradio、PyTorch（訓練、`torch.compile`、export、jit），輸出都相同。

這一輪修掉的錯：多個容器共用快取時暫存檔互撞；函式看到的參考計數比直譯器多 1，使 pandas 少發 `ChainedAssignmentError` 警告。現在參數與直譯器一樣是「借」給被呼叫的函式（`tests/dyn_refcounts.py`）。

```
python3 tests/test_dyn.py                 # 物件模式的回歸測試
PYTESTS=... OUT=... python3 tests/compat/run.py -j 4 test_re test_json   # 官方測試，逐項比較
PYTHON tests/compat/suite.py -j 4 -t 150 -o OUT jinja2=原始碼目錄:tests   # 套件自己的測試，逐項比較（用 bwrap 隔離）
bash tests/compat/apps/run.sh PYTHON OUT web_api graphs                  # 實際使用的程式
```

### 速度

**沒有標註的程式速度與 CPython 差不多。** 簡單迴圈在最佳化後比直譯快約 30%，小函式很多的程式可能慢幾個百分點（Django 的測試慢約 4%）。以下是 2026 年 12 月、改進之前量的：事先編譯後，16 個工作負載（`benchmarks/apps_bench.py`）的幾何平均多次量測為 1.01–1.11 倍，其中 `aes` 用了型別檔（約 2.5 倍）；15 個熱門套件的工作（`benchmarks/popular_bench.py`）為 1.04–1.05 倍，範圍 0.87（jedi）到 1.48 倍（click）。大幅加速來自型別標註與 native int：

| 套件（小幅修改，`examples/patches/`） | 改動 | 原版 | 修改後 | 倍數 |
|---|---|---|---|---|
| google-crc32c 的純 Python 版 | +7 −3 行 | 19.3 ms | 0.43 ms | 45x |
| pypdf 的 PNG 預測（混合類型） | +40 −70 行 | 12.4 ms | 0.31 ms | 40x |
| hpack 的 Huffman 解碼 | +21 −28 行 | 1.95 ms | 0.12 ms | 16x |

修改後各套件自己的測試結果與原版完全相同（188、2,687、88 項）。

- 沒有事先編譯時（快速編譯，不最佳化），執行約為直譯器的 0.9 倍速。
- 啟動較慢：空程式 0.04 秒（直譯器 0.01 秒），yt-dlp 約多 0.2 秒，NumPy＋pandas＋SciPy 約多 0.3 秒。
- 第一次執行要編譯：yt-dlp 約 6 秒，SymPy、NumPy＋pandas＋SciPy 約 25 秒。整個標準函式庫（570 個檔案、14,010 個函式）最佳化編譯 41 秒（4 個行程）。
- 主要的剩餘成本是 Python 函式互相呼叫：每次仍建立真正的 frame，比直譯器慢約 3–5 ns。

## 沒有標註的程式：自動推導型別（實驗）

`python -m fastpy.core.infer 檔案` 為沒有標註的程式提議型別，通過檢查器的函數才會編譯。自己的 benchmark 追回大部分速度（26.8 倍，人工標註 31.3 倍）；沒看過的官方程式 21 項的幾何平均約 7.3 倍（中位數 5.3 倍，各項從 0.9 到 143 倍）。推導的函數在整數超過 64 位元時會拋 `OverflowError`，和 Python 不同；`exact=True` 保證答案與 Python 相同（見下節），自己的程式約 26 倍，官方程式約 9.5 倍（中位數 8.4 倍）。以 C 為準，官方 21 項平均花 C 的約 2.5 倍時間（`exact` 2.7 倍；CPython 71 倍），重跑約有一成的差異。詳見 [docs/untyped-experiment.md](docs/untyped-experiment.md)。拿哪些程式量速度見 [docs/speed-targets.md](docs/speed-targets.md)。

## 答案保證與 Python 相同：`__fastpy_exact__ = True`

在模組開頭寫這一行，整個模組的 `@native` 函數就不會因為 64 位元而與 Python 不同：

- 可能溢位、但還沒改動外面看得到的東西：放棄，由 Python 從頭重做這次呼叫。
- 已經改了東西：先試著證出之後的運算都放得進 64 位元，必要時加上參數範圍的條件（進入函數時檢查，不符就交給 Python）。
- 證不出來：**從中間接手**（`fastpy/core/resume.py`）。真的放不下時，把當時的變數、迴圈走到哪裡、這個敘述裡已經做完的呼叫的結果交給 Python，從那個敘述繼續做到函數結束；做過的事不會再做一次。結果放不下時，呼叫它的函數也同樣接手。接手一次約 0.6 微秒，沒發生就不花時間。
- 都做不到：不編譯，留在 Python；原因在 `fastpy.core.units.why`。目前是用到 `buffer`、`async def`，或同一個敘述裡已做完的事無法略過時。

**標註與實際不符時**：標註寫 `list[P]`，裡面卻有別種物件（鴨子型別、`None`、數字），在 `exact` 模式不是錯誤，而是交給 Python：能用就照用，不能用就拋 Python 自己的例外，做過的事不重做。list、dict、tuple、巢狀解包、`zip`／`enumerate`、`pop`、`__getitem__`／`__add__` 被子類別覆寫都一樣（`tests/test_ducks.py`）。預設模式仍拋 `TypeError`。

- 推導式中途無法接手。每一項會改動東西時（`[v.step() for v in vs]`），先把所有項目的型別看過一遍再開始。執行途中才被放進不同型別的物件，仍拋 `TypeError`。內層迴圈的項目也會改動東西時，整個函數留在 Python。
- 欄位仍由原生類別在存入時檢查，`exact` 也一樣：`h.p = 5` 拋 `TypeError`。

編譯器自己推導（`fastpy/core/passes.py`、`exact.py`）：變數、欄位、回傳值與參數的範圍；迴圈次數上限；遞迴是否會停；函數改了什麼、會不會拋例外。`assert 0 <= n < 1000` 會被當成事實使用，因為它在執行時檢查。

**普通的 Python 程式**：參數全部只寫 `object`（或不寫）也能進 `exact`。內層函數、lambda、內層類別、函數裡的 `import`、海象運算子、連鎖比較都支援；內層函數本身由 Python 執行，外層編譯（`fastpy/core/inner.py`）。標準函式庫的 93 個模組這樣編譯後，跑 CPython 自己的測試，結果見[自己的 CPython](docs/own-cpython.md)。這只表示能編譯且答案相同，沒有型別的函數不會因此變快。

**堆疊框架**：會執行到不明程式碼的函數有真正的框架（`fastpy/core/frames.py`），`sys._getframe`、`warnings` 的 `stacklevel`、`logging`、traceback 看到的與 Python 相同。只做計算的函數沒有框架，也不花時間。框架裡的 `f_locals` 是空的。

限制：

- 原生類別的 int 欄位與 `list[int]` 的原生儲存只有 64 位元。Python 程式碼存更大的數進去會拋 `OverflowError`。例外是接手後的那段 Python：它可以把任意大小的整數放進原生 list／dict，那個容器會就地換成另一種型別，之後用到它的函數由 Python 執行。
- 計數器類的結論假設單次執行不到 2^54 步（每秒三十億步約需兩個月）。
- 遞迴比 Python 的上限深時，編譯版可能成功，Python 則拋 `RecursionError`。
- 標註為 `float`（或 `int`）的地方會把整數（或布林值）換成那個型別：`def f(x: float)` 收到 `3`，回傳的是 `3.0`。數值相等，印出來不同；`object` 則保持原樣。
- 只用新編譯流程；它不支援的寫法（`async def`、有自己 method 的 `list` 子類別…）留在 Python。`class X(list): pass` 有原生存取，標註寫 `X[T]`。混用多時可能比全用 Python 慢。
- 第一次執行要分析與編譯：幾百行的程式約 0.4–5 秒（最慢的 `go` 約 12 秒），機器碼會快取，分析不會。範圍分析只重看輸入有變的部分，`tests/test_ranges.py` 會與全部重算的結果核對。

測試：`tests/test_exact.py`、`tests/fuzz_exact.py`、`tests/fuzz_resume.py`（專測接手：改了東西、印了字之後才放不下）。設 `FASTPY_CHECK_RANGES=1` 會在執行時檢查編譯器宣稱的每一個範圍。

## 例外、`with`、任意物件、`array.array`

新編譯流程支援的寫法（測試：`tests/test_programs.py`，兩種模式都與 Python 比對）：

- `try`／`except … as e`／`else`／`finally`、`raise`（含 `from`）、`with`。在 `try` 或 `with` 裡面放不下時，也能從中間交給 Python。
- `match`：先改寫成意思相同的 `if`（`fastpy/core/match.py`）。值、類別、`|`、`as`、`match a, b:`、guard 都可以；序列與字典的模式仍由舊流程（預設）或 Python（`exact`）執行，比較慢。沒有跑過 `__init__` 的物件，在 Python 是「不符合」，這裡會拋 `AttributeError`。
- 型別寫 `object` 的值可以做一般運算：屬性、method、下標、加減、比較、迴圈。這些由 Python 執行，速度與直譯器差不多；好處是同一個函數的其他部分能編譯。
- 呼叫時的 `f(*xs, **d)`。長度已知的 tuple 會直接展開；其他情形由 Python 呼叫。
- 函數自己的 `*args`、`**kwargs` 參數，以及不是常數的預設值（`f(x, table={...}, find=bisect)`）。
- `classmethod`。用到 `cls` 的 class method 從子類別呼叫時由 Python 執行。
- 欄位在子類別裡是別種型別（兩種都要是物件，如 `list[int]` 與 `str`；`int` 換成 `float` 不行）。
- 產生器：`yield`、`yield from`、`x = yield y`、`send`／`throw`／`close`。`yield` 必須是整個敘述或整個右邊；參數不能是原生 list／dict。`for` 迴圈走訪已編譯的產生器時不建立產生器物件，見[定理庫](docs/theorems.md)。
- 不同型別的容器用 `==`／`!=` 比較（如 `list[object]` 與 `list[int]`）。
- `frozenset[T]`。元素是 0–63 的整數時用位元遮罩運算；迭代順序與 Python 相同。
- `object` 上的大整數：`a*b ± c*d` 合成一趟計算；有 GMP 時大數乘除交給它。
- `list(map(f, xs))`、`''.join(map(str, xs))` 等會馬上用完的 `map`。
- `array.array` 寫成 `array['d']`。讀寫元素不經過 Python 物件，不複製，也不用改程式。用一個只有數字的 list 做 `array`（例如 `array('B', [0] * n)`）時，數字直接寫進去，不逐一做成物件；放不下的數字照 Python 拋例外。
- `isinstance(x, 內建型別)` 的答案在編譯時已知時，不會走的那一邊不檢查也不編譯。
- 精確模式下，被呼叫的函數什麼都還沒改就放棄時，只有那一次呼叫改由 Python 做，不必整個交出去。

限制：子類別把同一個欄位存成別種型別時（scimark 的 `ArrayList.data`），欄位只能是 `object`，元素存取就慢。

## 要求與檢查

- **要求**：`@native(no_python=True)`、`with no_gil:`，或不改程式碼、在命令列用 `check --mode`。可用的有 `no_side_effect`、`no_python`、`no_gil`、`known_types`、`parallel`、`consistent`。編譯器證不出來就指出哪一行。
- **前提**：`@native(assume="0 <= n <= 1000000")` 只用來加速，不成立時走一般版本，答案不變。編譯器會回報前提是矛盾、一致還是無法判定。`python3 -m fastpy.core suggest prog.py` 讓編譯器自己找出有用的前提。
- **平行迴圈**：`@native(parallel=True)` 證明各輪互不影響後分給多個核心，4 條執行緒快 3.4～4.1 倍。
- **靜態檢查**：`python3 -m fastpy.core check 檔案.py` 對任何 Python 程式找出打錯的名稱、屬性與參數，不需要標註。

用法、量測與限制見[模式與檢查](docs/modes.md)；多執行緒與放開 GIL 見[執行緒安全](docs/threads.md)。

## 之後的方向

[在 uv 專案裡使用](docs/uv.md)。

[自己的 CPython 3.14](docs/own-cpython.md)：以 CPython 為起點、逐步換掉執行的部分。

[想法與動機](docs/vision.md)：為什麼把最佳化、型別、模式、檢查都統一成證明。


[定理庫](docs/theorems.md)（已可使用）：證明兩種寫法等價，編譯器就自動換成較快的一種；加一條定理就多一種加速，不必改編譯器。

[程式證明的設計筆記](docs/proofs.md)：用前面的檢查證明 `eval` 的內容、省略不會發生的例外、省略 ref count 等例子。只有構想，尚未實作。[缺口分析與前人經驗](docs/proofs-analysis.md)列出參考系統與建議的順序。

[用證明加速普通的 Python](docs/proofs-for-speed.md)：可以拿來用的前人成果、我們的切入點、上限實驗與下一步。

## 已知限制

- 物件配置與 refcount 密集的程式仍慢：linkedlist 1.7 倍、binarytrees 1.3 倍於 C；這兩題，以及官方的 richards、deltablue、raytrace 都輸 PyPy。
- 上面 45 題是自寫的小程式；官方 pyperformance 的結果與範圍見該節。
- 有宣告物件型別的欄位在指派時檢查，型別不符當場丟 `TypeError`；把普通 list 指派給 `list[int]` 欄位會複製一份並發出警告。
- 載入時會把 glibc 的記憶體歸還門檻調高到 64 MB，整個行程都受影響。
- 第一次呼叫要付 gcc 的編譯時間，之後有快取。型別已知的函式第一次整批編譯；參數沒標註的函式在各自第一次被呼叫時，連同它用到的函式單獨編譯（小函式約 0.25 秒一個，與模組大小無關）。
- 被巢狀函式抓取的未標註區域 list 不會自動改用原生儲存，需要寫 `xs: list[int] = []`。
- 回傳的 `list[int]` 是原生 list 物件：行為像 list，但 `isinstance(x, list)` 為假。
- 向量化的迴圈在結束時才回報溢位，所以丟出 `OverflowError` 後，該迴圈寫過的 list 內容不可信。
- 與 CPython 語意的已知差異：留給舊引擎的函式假設模組內的 `@native` 函式不會被重新綁定（新流程會監看模組變數、類別常數、method 與內建函數名稱，一變就重編；正在執行中的呼叫由 Python 從中間接手，見下）；`range` 的邊界須放得進 i64；
  浮點 `sum()` 遇到空序列回傳 `0.0`；負數的分數次方丟 `ValueError`；編譯後的迴圈無法用 Ctrl-C 中斷；class 的數值欄位預設為 0。
- 物件釋放的時間與順序（`__del__`）和 Python 相同，包括運算式中途的暫存物件、`del x`，以及 `exact` 模式中途交給 Python 接手之後。例外：
  - Python 直接呼叫編譯函式時，參數由呼叫者拿著，所以函式裡換掉或 `del` 參數，物件要到呼叫結束才釋放（所有 C 函式都是如此）。
  - 例外的 traceback 在 Python 會留住各層的變數；編譯的函式離開時就釋放。
  - 留給舊引擎的函式，同一個變數換掉的舊物件可能到函式結束才釋放。
- 只在 x86-64 Linux、CPython 3.14（有 GIL）測試過。

### 保證沒有副作用

`@native(no_side_effect=True)`：編譯器證不出來就丟 `NotProved` 並指出是哪一行，不會只相信宣告。`python3 -m fastpy.theorems prove 檔案.py` 列出每個函數的結果，並由 Lean 檢查證明。定義與限制見 [docs/theorems.md](docs/theorems.md)。

### 檔案被改過

編譯用的原始碼一定要與正在執行的程式相同（`engine._source_of` 比對 bytecode）。匯入後才改檔案、`importlib.reload`、或有工具改寫過函數（例如 pytest 對 `assert` 的改寫）時，對不上的函數留給 Python 執行。測試：`tests/test_reload.py`。

### 執行到一半，用到的東西被換掉

`f` 執行時呼叫了別的 Python 程式碼，而那段程式換掉了 `f` 用到的函數、method、類別常數、模組變數或內建函數名稱。兩種模式都照 Python 的規則，從換掉之後開始用新的（`fastpy/core/stale.py`）：

- 每份機器碼有一個「已過期」旗標。可能跑過外部程式碼之後（呼叫物件、物件的 `==`、`__del__`…），下一個敘述先看旗標；過期就由 Python 從那個敘述接手。等它回傳的編譯函數也一樣。
- 不能接手的地方（推導式中間、含 lambda 的函數），用到函數、method、常數時照 Python 重新查名稱。
- 成本：官方程式的速度沒有可測的下降（`go` 預設模式約慢 5%）；第一次編譯的時間約多 0–100%，之後有快取。

還沒涵蓋：

- 推導式中間換掉的內建函數（`len`…）、類別的運算子 method 與 `__init__`，要到下一個敘述才生效。
- 直接改 `builtins` 模組本身，不會被發現。
- 新函數回傳的型別與原本標註不同，而等它的編譯函數又停在不能接手的地方時，丟 `TypeError` 或 `OverflowError`，不會給錯的答案。
- 退回舊引擎的函數（只有預設模式）仍用舊的。

測試：`tests/fuzz_stale.py`、`tests/test_stale.py`、`tests/test_order.py`（`a.h(cb())`：`cb()` 換掉 `h` 時，這一次仍用舊的，與 Python 相同）。

## 執行

```bash
for t in hints features stdlib generators globals syntax partial core core_objects core_classes buffers dyn infer modvars fnvalues classchange values anyobject exact programs big theorems model effects stale claims lint parallel premises suggest stack fuse del bare reload ranges dispatch random pieces leaf once order truth ends sublist ducks set_two official_types unpack shared_lists cache borrow late match imports ordinary far twins; do python3 tests/test_$t.py; done
python tests/exact_stdlib.py textwrap shlex              # 標準函式庫的模組用 exact 編譯後跑 CPython 的測試（需要有 `test` 套件的 Python；WHY=1 列出沒編譯的原因）
python3 benchmarks/coverage.py                            # 標準函式庫有多少函數的語法能進 exact
python3 benchmarks/pyperf/against_c.py -j 4               # 官方程式與 C 比較，答案須與 C 相同
python3 -W ignore benchmarks/big.py                      # go 與 raytrace 放大到 C 要跑 4–5 秒（可加題名，如 `go`；--no-cpython 略過很慢的 CPython）
python3 tests/fuzz_apart.py 0 70                          # 拆開的 tuple：答案與物件消失的次序
python3 tests/fuzz_match.py 0 10000                       # match 改寫前後的意思相同
python3 -W ignore benchmarks/where.py exact raytrace      # 時間花在哪裡（取樣；不需要 perf 權限），可再加秒數與函數名看每個指令
tests/run_fuzz.sh 6 12                                    # 純量運算的差分 fuzz
FASTPY_CHECK=1 FUZZ=fuzz_loops tests/run_fuzz.sh 6 12     # 迴圈；並逐一驗證被移出迴圈的檢查
FUZZ=fuzz_objects tests/run_fuzz.sh 6 10                  # 物件：內聯、借用參考、別名、洩漏
FASTPY_PARTIAL=2 FUZZ=fuzz_objects tests/run_fuzz.sh 6 10   # 同上，但每個函式都分開編譯（0 = 每次重編整個模組）
FUZZ=fuzz_push tests/run_fuzz.sh 6 4                      # 產生器迴圈：各種離開方式、溢位、例外
python3 tests/fuzz_parallel.py 0 60                       # 平行迴圈與 CPython 比對
FASTPY_CHECK_STACK=1 python3 tests/fuzz_stack.py 0 40 exact   # 放在 stack 的物件與 CPython 比對（結尾加 c：C 後端）
python3 tests/fuzz_fuse.py 0 40 exact                     # 兩個迴圈合成一個，與 CPython 比對（結尾加 c：C 後端）
python3 tests/fuzz_bare.py 0 25                           # 可能是 None 的數字，與 CPython 比對（結尾加 c：C 後端）
python3 tests/fuzz_once.py 0 30                           # 每圈都一樣的物件，與 CPython 比對
python3 tests/test_borrow_any.py                          # 類別不明、有 __del__ 的物件：消失的時間也要與 CPython 相同
python3 tests/fuzz_borrow.py 0 20 exact                   # 不計數的變數，與 CPython 比對；記憶體釋放後即覆寫（結尾加 c：C 後端）
python3 tests/fuzz_cond.py 0 14                           # 隨機的條件與型別收窄，與 CPython 比對
python3 -m fastpy.theorems check                          # 重新證明、比對並測量全部定理（需要 Lean 4）
FUZZ=fuzz_syntax tests/run_fuzz.sh 6 10                   # 巢狀函式、參數種類、match、yield、closure
benchmarks/par.sh native && python3 benchmarks/vs_c.py    # 與 C 比較
python3 benchmarks/pyperf/port.py; python3 benchmarks/pyperf/check.py    # 產生標註版、核對答案
benchmarks/pyperf/measure.sh; python3 benchmarks/pyperf/table.py          # 用 pyperf 量測並列表
benchmarks/pyint.sh && python3 benchmarks/vs_c.py pyint   # int 維持 Python 語意的對照
python3 benchmarks/ir.py conv life                        # 與 C 的 LLVM IR 比較
```

## 授權

本專案自己的程式採用 [Apache License 2.0](LICENSE)。

來自其他專案的部分保留原本的授權與版權聲明，不改為 Apache：改自 CPython 的 `cpython/patches` 與 `fastpy/stdlib`（PSF 授權）、來自 pyperformance 的測試程式（MIT），以及 `examples/patches` 裡對其他套件的修改。完整清單見 [licenses](licenses/README.md)。
