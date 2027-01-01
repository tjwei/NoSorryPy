# 執行緒安全：什麼時候可以放開 GIL

> **實驗性，很新，測試範圍有限**：只在一台 x86-64 機器上、最多 8 個執行緒測過，沒有用執行緒檢查工具，也沒有長時間或大型程式的測試。詳見[測試範圍](status.md#多執行緒測到哪裡)。不想用就設 `FASTPY_FREE=off`。

CPython 不知道一段程式會碰到什麼，所以預設全部上鎖。我們的做法：**證明得出來的函數就放開 GIL，證不出來就維持上鎖**。判斷能力不足只會少賺速度，不會算錯。

```python
from concurrent.futures import ThreadPoolExecutor
from fastpy import native

@native                                   # 自動判斷；寫成 @native(thread_safe=True) 則證不出來就報錯
def primes(n: int) -> int:
    s = [True] * (n + 1)
    c = 0
    for i in range(2, n + 1):
        if s[i]:
            c += 1
            for j in range(i * i, n + 1, i):
                s[j] = False
    return c

with ThreadPoolExecutor(8) as ex:
    print(list(ex.map(primes, [3_000_000] * 8)))
```

同樣 8 份工作，只改執行緒數（2027-01-01，同時還有其他測試在跑，是概略值）：

| 程式 | 1 | 2 | 4 | 8 | 8 個快幾倍 | 不放開 GIL |
|---|--:|--:|--:|--:|--:|--:|
| 篩法（`list[bool]`） | 37 ms | 19 | 10 | 6 | 6.1 | 1.0 |
| 矩陣（`list` 的 `list`） | 30 ms | 21 | 15 | 11 | 2.7 | 0.7 |
| 物件，欄位有 `list` | 248 ms | 119 | 65 | 33 | 7.6 | 0.9 |
| 八皇后型遞迴 | 46 ms | 25 | 13 | 7 | 6.7 | 1.0 |

標準 CPython 3.14 在這四題上，執行緒數都不影響時間。

## 一、條件

函數碰到的每個地方屬於三類之一：

| 類別 | 是什麼 | 可以讀 | 可以寫 |
|---|---|:-:|:-:|
| `own` 私有 | 這次呼叫自己建立、而且沒有傳出去的東西 | ✓ | ✓ |
| `fixed` 固定 | 執行期間沒有人會寫的東西，例如型別 | ✓ | |
| `common` 共用 | 其餘全部，**包含別人看得到的物件的引用計數** | | |

函數滿足以下兩點就是執行緒安全：

1. 只讀寫 `own`，只讀 `fixed`，不碰 `common`。
2. 私有物件的位址只放進其他私有物件裡。

## 二、證明了什麼

定理在 [`library/threads.lean`](../fastpy/theorems/library/threads.lean)，由 Lean 檢查：

- **`moment`**：滿足條件 1 時，不論其他執行緒的步驟怎麼穿插，結果都等同於整個呼叫在**開始的瞬間**完成，也等同於在**結束的瞬間**完成。這正是拿著 GIL 所保證的事。
- **`unseen`**：滿足條件 2 時，私有物件的位址永遠不會被其他執行緒知道。
- **`enough`、`stays`**：逐一檢查每個指令，就足以得到上面兩點。

每個函數可以產生自己的證明，交給 Lean 核對：

```bash
python3 -m fastpy.core check prog.py --mode thread_safe --lean
```

證不出來時會說原因與行號，例如 `it gets 'xs' from outside (a list), which another thread may use as well`。

**需要相信、沒有證明的部分**：

- `fastpy/theorems/threads.py` 的 `Look.of`：每個中間碼指令碰到哪一類。不認得的一律算 `common`。
- 從中間碼到機器碼的翻譯，以及執行期的 C 程式（`rt_own.c`、`rt_par.c`）。
- 定理假設各步驟依某個順序發生。私有的東西只有一個執行緒使用，所以和處理器的記憶體順序無關。

## 三、目前認得的私有物件

- 數字。
- 元素是數字的 `list`，以及這種 `list` 的 `list`（可以多層）。能用的操作：建立、`[x] * n`、串列生成式、讀寫元素、`append`、`extend`、`pop`、`len`。
- 原生類別的物件，欄位是以上各種或其他這類物件；類別沒有 `__del__`，欄位不能是 `None`。
- 可以傳給其他原生函數，也可以遞迴。

**還不行**：參數是 `list`、`buffer` 或物件，回傳物件，`str`、`dict`、`set`、`tuple` 物件，`sort` 與切片，讀寫模組變數，以及沒有型別標註、由物件模式執行的程式。

## 四、怎麼執行

- 放開 GIL 時執行的是另一份副本。它建立的物件放在自己的記憶體，不經過 Python 的配置器，垃圾回收也看不到；呼叫結束時一次清掉。
- **出錯時**副本只回報失敗。這時沒有任何東西離開過這次呼叫，所以拿回 GIL 後由原本的版本從頭再跑，丟出該有的例外，或改用大整數。代價是這種呼叫最多花兩倍時間。
- **證明只保證安全，不保證划算**：別的執行緒可能拿著 GIL 5 ms。所以只有在有其他 Python 執行緒、函數有迴圈或遞迴、而且上次執行超過 0.1 ms 時才放開。
- `FASTPY_FREE=off` 關閉，`always` 每次都放開（測試用）。

## 五、測試

- `tests/test_free.py`：例外、追蹤、遞迴上限、記憶體是否全部釋放、短函數不放開。
- `tests/test_threads.py`：哪些證得出來、原因是否正確，以及 Lean 會拒絕錯誤的證明。
- `tests/fuzz_free.py`：隨機函數由 3 個執行緒同時呼叫，與 Python 比對，並計算真正放開 GIL 的次數。
