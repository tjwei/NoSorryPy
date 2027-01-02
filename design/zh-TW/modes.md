# 模式與檢查：把要求寫成敘述，由編譯器證明

一個模式就是一個敘述（「這個函數不執行 Python 程式碼」）。編譯器證明它，或指出卡在哪一行；不會只相信宣告。背後的想法見 [vision.md](vision.md)。

## 模式

| 名稱 | 意思 | 會推出 |
|---|---|---|
| `no_side_effect` | 呼叫前就存在的東西，呼叫後都沒變 | |
| `no_python` | 不執行任何 Python 程式碼（可以用 CPython 的 C 函數，例如建立 list） | |
| `no_gil` | 不碰任何 Python 物件，只要沒丟例外 | `no_python` |
| `known_types` | 沒有型別不明的值 | |
| `parallel` | 至少一個迴圈各輪互不影響，並分給多個核心執行 | 那個迴圈 `no_gil` |
| `thread_safe` | 執行期間可以放開 GIL：對其他執行緒來說，整個呼叫像在一瞬間完成，見 [threads.md](threads.md) | |
| `consistent` | 函數的前提彼此不矛盾，見[前提](#前提) | |

## 嚴格與寬鬆：前提從哪裡來

*2027-01-02 決定。第一個已經實作：`__fastpy_relax__ = ("int_as_float",)`，對整個模組有效。*

CPython 有些行為只是它的做法剛好如此：set 的順序、物件消失的時刻、兩個相等的常數是不是同一個物件。另一些是語言保證的，但不是每個人都需要，例如浮點數依序相加。遵守它們可能要付出速度。以 C 來量，依序加總 4,096 個浮點數的時間是不限順序的 6 到 8 倍，因為處理器無法一次加好幾個。

這不是第二個編譯器，也不是 `-ffast-math` 那樣的一個大開關。最佳化就是定理：*若 P 成立，快的版本做的事相同。* 不同的只有 P 從哪裡來：

1. **證明出來。** 這樣嚴格模式也直接用快的版本，不需要任何人同意。如果相關的類別都沒有 `__del__`，也沒有弱參考，就看不出物件何時釋放。如果已知浮點數都是整數值，而且每個部分和都小於 2**53，用什麼順序加都一樣。
2. **執行時檢查。** 不成立就走嚴格的版本，答案相同。
3. **使用者同意**，而且要指名：`@native(relax="float_order")`。只有這一種可能讓答案不同，`explain` 必須說明同意了哪些前提、用在哪裡。

編譯器依這個順序嘗試。所以證明能力變強，嚴格的程式就會變快；能證明的寬鬆前提，就不再算是放寬。每個前提有自己的名字，可以任意組合；預設是嚴格。語言保證的行為，不會包含在籠統的「寬鬆」設定裡。

前提要先量過代價，才給它開關：拿掉所有溢位與索引檢查只快 8%，所以那些檢查保留。也要先數過用處：7,599 個真實程式檔裡，只做浮點數加總的迴圈大約兩處，所以 `float_order` 是給用純 Python 做計算的程式用的，不必最先做。

## 三種指名方式

**寫在函數或區塊上**（像 Numba）：

```python
from fastpy import native, no_gil

@native(no_python=True, known_types=True)
def f(xs: list[int]) -> int: ...

@native
def g(xs: list[int], s: str) -> int:
    t = s.title()
    with no_gil:                       # 只要求這幾行
        n = 0
        for i in range(len(xs)):
            n ^= xs[i]
    return n + len(t)
```

證不出來時，第一次呼叫丟 `NotProved`。同一個檔案裡有一個函數證不出來，整個檔案的原生函數都不能用，和編譯錯誤一樣。`FASTPY_MODE=off` 時這些寫法都沒有作用，程式照常由 Python 執行。

**在命令列**（像 Cython 的編譯選項，不改程式碼；沒有型別標註的程式會先推導）：

```bash
python3 -m fastpy.core check prog.py --mode no_python,known_types
python3 -m fastpy.core check prog.py --mode no_gil --only f --lines 10-24    # 只問某幾行
python3 -m fastpy.core check prog.py --mode parallel --lean                  # 證明交給 Lean 檢查
```

**用環境變數**（只有平行）：`FASTPY_PARALLEL=1` 把所有證得出來的迴圈都分給多個核心。

`--lines` 可用於 `no_python`、`no_gil`、`known_types`。

## 平行迴圈

```python
@native(parallel=True)
def scale(xs: list[int], ys: list[int]) -> int:
    s = 0
    for i in range(len(xs)):
        xs[i] = ys[i] * 3
        s += i
    return s
```

- **定理**（`theorems/library/parallel.lean`）：每一輪只寫自己的位置、而且沒有別輪讀寫那個位置時，各輪怎麼分配、怎麼交錯，記憶體的結果都一樣；總和拆成幾份再加也一樣。
- **編譯時證明**：每個寫入的位置都是「第幾輪 + 固定距離」，同一個 list 的其他存取也在同一個位置。這張表交給 Lean 檢查。
- **執行時測試前提**：兩個名字可能是同一個 list，所以先檢查寫入的記憶體沒有和別的重疊。重疊就照原本的順序執行。
- **中途出錯**：先備份要寫的部分。任何一輪出錯就全部還原，再依序執行一次，例外和留下的資料都與 Python 相同。
- 太短、不值得分的迴圈自動依序執行。`FASTPY_THREADS=n` 設定執行緒數，預設用全部可用的核心。

可以：`range` 迴圈（一次加 1）、巢狀迴圈、`list`、`array`、`buffer`、二維 list、呼叫其他原生函數、整數的 `+= -= ^= |=`。

不行，會說明理由：`xs[i] = xs[i-1]`、float 加總（順序不同，結果會有微小差別）、建立新物件、改變 list 長度、改物件欄位、`print`、`break`。

量測（`benchmarks/parallel`，秒，4 次取最快；C 為 `gcc -O3 -march=native -fopenmp`）：

| 程式 | 1 執行緒 | 4 執行緒 | 加速 | C，4 執行緒 | 是 C 的幾倍 |
|---|---|---|---|---|---|
| 矩陣相乘 500×500 | 0.109 | 0.032 | 3.4 | 0.013 | 2.5 |
| Collatz，200 萬 | 0.301 | 0.073 | 4.1 | 0.061 | 1.2 |
| Mandelbrot 1600×1000 | 0.155 | 0.040 | 3.8 | 0.040 | 1.0 |
| 8000 點的作用力 | 0.147 | 0.038 | 3.9 | 0.012 | 3.1 |

傳進普通 Python `list` 時，進出要複製，這部分只用一個核心。資料由原生函數建立（或用 `buffer`）才有上面的速度。

注意：

- 預設模式下，如果只有「加到一半」會超出 64 位元、最後的總和卻放得下，平行版會給出正確總和，依序執行則丟 `OverflowError`。精確模式兩者都給 Python 的答案。
- 執行平行迴圈時，GIL 一直由呼叫的執行緒拿著，其他 Python 執行緒要等迴圈做完。純數值函數不同，見下一節。
- 迴圈太短時不分工，之後幾次呼叫也不再嘗試；但次數超過上次兩倍時會重新評估。

## 多個 Python 執行緒

證得出「執行緒安全」的函數，執行時會自動放開 GIL，一般的 `ThreadPoolExecutor` 就能用到多個核心。條件、證明方法與實測見 [threads.md](threads.md)。

## 前提

使用者知道、編譯器看不出來的事，可以寫成前提。編譯器拿它來省掉檢查，並判定前提之間有沒有矛盾。

```python
@native(assume="0 <= n <= 1000000 and 0 <= k <= 1000")
def f(n: int, k: int) -> int: ...

@native
def g(xs: list[int], ys: list[int]) -> int:
    assert all(0 <= x < len(ys) for x in xs)      # 函數開頭的 assert 也算前提
    ...
```

不改程式碼時，用 `check --assume "f: n > 0"`，或執行時設 `FASTPY_ASSUME="f: n > 0; P.m: k < 9"`。

- **`assume` 不會改變答案**。進入函數時先測試；不成立就走沒有前提的那一份程式。寫錯前提只會變慢。
- **`assert` 必須成立**，不成立就丟 `AssertionError`，和 Python 一樣。
- **能寫的**：`int` 參數、`len(...)`、整數常數的 `+ - *`，除以正常數的 `//` 和 `%`，比較、`and`、`or`、`not`，以及 `all(... for x in xs)`（`xs` 是 `list[int]`，不能放在 `or`、`not` 裡面）。其他條件寫在 `assume` 裡會報錯；寫在 `assert` 裡則照常執行，只是不拿來加速。

### 三種回答

```bash
python3 -m fastpy.core check prog.py                             # 有矛盾是 error，無法判定是 warning
python3 -m fastpy.core check prog.py --mode consistent --lean    # 每個函數都回答，證明交給 Lean
```

| 回答 | 附上 | 例子 |
|---|---|---|
| 有矛盾 | 互相衝突的那幾條，Lean 可檢查的證明 | `these premises contradict each other: n > 20, n <= 10` |
| 一致 | 一組滿足所有前提的值，Lean 可檢查 | `for example n = 3, len(xs) = 4` |
| 目前無法判定 | 卡在哪一行、哪一條 | `n * m == 1000003`（要會分解質因數） |

- `assume` 有矛盾時，第一次呼叫就丟 `NotProved`。只有 `assert` 互相矛盾時，程式照 Python 的規則執行（每次都丟 `AssertionError`），由 `check` 回報。
- `@native(consistent=True)` 要求一定要證出一致，無法判定也算不通過。
- 參數沒有型別標註時先推導；推導不出 `int` 就是無法判定。

隨機測試 4500 組前提：1004 組矛盾、3441 組一致、55 組無法判定，和逐一嘗試小數值的結果沒有衝突。另外 200 組的證明 Lean 全部接受。

### 能快多少

2 萬個元素，微秒，已含進入時的測試：

| 迴圈 | 沒有前提 | 有前提 | 加速 |
|---|---|---|---|
| `s += i * k`，知道 `n`、`k` 的範圍 | 7.8 | 0.78 | 10 |
| `s += x * x`，知道 `xs` 內容的範圍 | 5.7 | 1.4 | 4.2 |
| `s += xs[i] * ys[i]`，同上 | 5.7 | 2.7 | 2.2 |
| `s += ys[x]`，知道 `x` 都在範圍內 | 6.5 | 5.8 | 1.1 |
| 同上，重複 10 次 | 64.4 | 42.7 | 1.5 |
| `out[x] += 1`，同上 | 8.4 | 5.4 | 1.5 |

前三列的加速來自向量化：省掉檢查以後，處理器才能一次算好幾個。關於內容的前提要先把整個 list 看一遍，所以迴圈本身不能向量化時好處較小，也可能變慢。

函數裡改過 `xs`，或改過可能與它是同一個的 list，關於內容的前提就不再使用。只換掉內容、不改長度時，關於長度的前提仍然有效。`assume` 會在進入時測試兩個參數是不是同一個 list；`assert` 沒有這個測試，所以會少用一些前提。

### 讓編譯器自己找前提

```bash
python3 -m fastpy.core suggest prog.py 程式的參數        # 只列出建議
python3 -m fastpy.core suggest --write prog.py          # 直接寫進 @native(...)
```

```
prog.py:9: squares: 10.4x as fast (1 call, 8.04 us -> 773 ns)
    @native(assume="0 <= k <= 1000000 and n <= 1000000")
prog.py:27: digits: nothing suggested: the best premise is not worth it, 1.03x as fast (1 call)
```

1. **觀察**：用一般 Python 把程式執行一次，記下進入 `@native` 函數時的範圍、長度和大小關係，並留下幾次呼叫。
2. **提出**：觀察到的都是候選。不影響編譯結果的刪掉，留下的界限盡量放寬，讓下次稍大的輸入也適用。
3. **量測**：重播留下的呼叫，和沒有前提的程式比，也和**對照組**比。對照組是一個不帶資訊的前提：加上任何前提都會讓函數本體變成兩份，速度可能因此改變，那不是前提的功勞。每個版本都把機器碼放在四個位置各量一次再取平均（[原因](#機器碼的位置)）。比兩者都快 1.1 倍以上才建議。

猜錯不會影響答案，因為 `assume` 在執行時會測試。寫 `--only f,g` 只看某些函數；`--seconds` 是執行程式的時間上限，預設 60 秒，到時間就用已經看到的；`--json` 給其他工具讀。

**注意**：你的程式會真的執行一次，包括它的輸出和寫檔。只有證明了 `no_python` 或 `no_side_effect` 的函數才會被重播。

不會有建議的情形，都會說明理由：方法、參數是物件、用到 `global` 或執行時才算出的全域變數、呼叫其他模組、已經寫了 `assume`。

拿 `benchmarks/` 的 45 個程式試：2 個函數得到建議，`bfs` 1.4 倍、`components` 1.1 倍，另外用獨立的計時確認過。其餘多半是現有的範圍推導已經夠了，或資料在函數裡面產生，前提幫不上忙。

### 機器碼的位置

指令完全相同的迴圈，放在記憶體的不同位置，速度可能不同。`FASTPY_SHIFT=0|16|32|48` 把每個函數整段移動這麼多位元組，只供量測用；`python3 benchmarks/layout.py` 對所有 benchmark 做這件事（Ryzen AI MAX+ 395）：

| | 換位置會差 10% 以上 | 最多差 |
|---|---|---|
| 我們，45 個程式 | 4 個：`kmp`、`knapsack`、`lcs`、`floyd` | 2.2 倍（`kmp`） |
| 手寫 C（gcc -O2），43 個程式 | 2 個：`kmp`、`lu` | 1.5 倍（`kmp`） |

- **沒有通用的好位置**：`gather` 怕第 32 位元組，`lcs` 怕 0 到 16，`kmp` 怕 48。把所有迴圈對齊到 64，平均沒有變快（1.006），`lcs` 反而慢 25%，所以沒有採用。
- **至少有兩種原因**：`kmp` 換成容易預測的資料後差距消失，像是分支預測；`lcs` 換了仍然存在，像是指令讀取。這台機器不開放處理器計數器，所以沒有直接證據。
- **比較兩個版本的編譯器時**，要比四個位置的平均。單一程式差 10% 到 30%，可能只是位置不同。

## 靜態檢查：不執行就抓出低級錯誤

`python3 -m fastpy.core check 檔案.py` 對任何 Python 程式都能用，不需要標註，也不執行程式。`error` 是執行到那裡一定會錯，`warning` 是可能會錯。

檔案用到 fastpy 時，另外檢查原生程式碼的型別規則；其他檔案要這樣檢查就加 `--native`。

- 沒定義的名稱、可能還沒有值的變數
- 不存在的模組、`import` 的名稱、模組／類別／內建型別的屬性，並猜你想打的是哪一個
- 參數太多、太少、名稱不對
- `"a" + 1` 這類運算、與標註不符的常數

故意把一個名稱打錯，被判為 `error` 的比例：

| 打錯的東西 | 自己的程式與 benchmark | 標準函式庫 | pyflakes（標準函式庫） |
|---|---|---|---|
| 變數、函數名稱 | 99% | 89% | 99% |
| 模組的屬性 | 83% | 71% | 0% |
| `self.` 的屬性 | 89–91% | 54% | 0% |
| 多給一個參數 | 61% | 74% | 0% |
| 其他物件的屬性 | 20–26% | 14% | 0% |

誤報：標準函式庫 573 個檔案、約 30 萬行，共 6 個 `error`，多半是沒人用的程式碼或真的錯誤。例如 `multiprocessing/sharedctypes.py` 呼叫 `get_context(force=True)`，但那個函數沒有這個參數。

最後一列是主要的缺口：物件的型別不明時就無法判斷屬性對不對。

## 哪些東西仍要相信

Lean 檢查的是定理，以及「這張表符合定理的條件」。表本身由編譯器產生，沒有被證明：

- 每種指令屬於哪一類（`theorems/steps.py` 的 `Kinds`）、迴圈讀寫了哪些位置（`core/parallel.py`）。
- 執行時的重疊檢查與還原（`core/rt_par.c`）。
- 編譯器其他部分、LLVM、CPython。
- 前提交給範圍推導之後的部分：哪些 list 沒被改過（`core/passes.py` 的 `items`）、推出的範圍。矛盾與一致的證明不在此列，那是 Lean 直接檢查的。
- `known_types` 相信參數標註；型別不符的呼叫在進入原生碼之前就會被擋下。

所以另外用測試把關：`tests/fuzz_parallel.py` 產生隨機迴圈（共用的 list、超出範圍、溢位），測試時倒著執行各輪，和 CPython 比對。把七項保護逐一拿掉，每一項都會被它發現。`tests/fuzz_assume.py` 對前提做同樣的事：前提成立與不成立、同一個 list 傳兩次、中途改 list。逐一拿掉保護時，它和 `tests/test_premises.py` 合起來只有一項沒發現，那一項與另一個檢查重複。

測試：`tests/test_claims.py`、`tests/test_lint.py`、`tests/test_parallel.py`、`tests/test_premises.py`、`tests/test_suggest.py`、`tests/fuzz_parallel.py`、`tests/fuzz_premises.py`、`tests/fuzz_assume.py`、`tests/fuzz_suggest.py`。
