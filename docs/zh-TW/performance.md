# 速度

[English](../performance.md) | **繁體中文**

## 重點

- 有型別，而且在做算術、跑迴圈、逐項處理 list、字串或物件的函數：往往是 CPython 的 10 到 100 倍快，通常花 C 的一到五倍時間。
- 主要在呼叫 `str` 和 `dict` 方法的函數，例如算字數、排表格：快 1.2 到 1.5 倍，因為 CPython 本來就用 C 做這些。這類程式要靠[執行緒](threads.md)變快。
- 沒有型別的程式：和 CPython 差不多。
- 花在 C 函式庫、網路、磁碟上的時間不會改變。

## 官方測速程式

![21 項官方 pyperformance 的執行時間和 C 相比](../images/speed.zh-TW.svg)

同樣 21 項的數字：是 C 的幾倍時間，越小越好。C 程式做的是同樣的事，答案也比對過。

| 程式 | CPython 3.14 | PyPy 3.11 | NoSorryPy | 精確模式 |
|---|--:|--:|--:|--:|
| meteor_contest | 47.6 | 25.7 | 6.03 | 6.69 |
| hexiom | 68.9 | 18.2 | 5.54 | 5.55 |
| chaos | 107 | 7.51 | 5.23 | 5.01 |
| nqueens | 88.2 | 21.1 | 5.11 | 6.03 |
| generators | 150 | 125 | 4.74 | 4.85 |
| deltablue | 31.4 | 2.35 | 3.21 | 3.11 |
| richards | 95.1 | 2.74 | 3.16 | 4.52 |
| float | 37.6 | 4.71 | 3.13 | 3.86 |
| richards_super | 121 | 3.21 | 3.12 | 5.04 |
| raytrace | 260 | 11.4 | 2.78 | 4.20 |
| scimark_sor | 333 | 2.36 | 2.73 | 2.55 |
| fannkuch | 19.6 | 4.48 | 2.38 | 2.62 |
| spectral_norm | 230 | 6.84 | 2.24 | 2.37 |
| scimark_sparse | 171 | 2.95 | 2.02 | 1.63 |
| scimark_lu | 1078 | 10.2 | 2.01 | 2.47 |
| go | 18.7 | 5.47 | 1.92 | 2.35 |
| scimark_fft | 288 | 4.39 | 1.72 | 1.57 |
| barnes_hut | 67.9 | 10.3 | 1.50 | 1.62 |
| nbody | 21.1 | 2.21 | 1.44 | 1.57 |
| pidigits | 4.59 | 3.51 | 0.89 | 0.87 |
| scimark_monte_carlo | 48.6 | 2.36 | 0.37 | 0.38 |
| **中位數** | **88.2** | **4.71** | **2.73** | **2.62** |
| **幾何平均** | **79.4** | **6.45** | **2.46** | **2.71** |

怎麼看這些數字：

- 同一台機器（AMD Ryzen AI MAX+ 395），2027-01-02。重跑約有一成的差異。
- 這 21 項是整套測試中純 Python 的程式。其餘約 100 項多半在測 C 函式庫、`asyncio`、樣板引擎和啟動時間，NoSorryPy 不會讓它們變快。
- 型別由我們的推導工具觀察一次執行之後加上。CPython 和 PyPy 執行的是沒有改過的原版；PyPy 有 3 秒暖機。
- 不含編譯時間。
- C 用 `gcc -O3 -march=native` 編譯。`scimark_monte_carlo` 比 C 快，原因在 gcc：改用 clang（後端和 NoSorryPy 一樣是 LLVM）編譯同一份 C，時間就和我們相同。

自己量（在下載的原始碼裡，並裝好 `pyperformance`）：

```bash
python benchmarks/pyperf/against_c.py
```

## 和 Node.js、Numba、PyPy 比較

![12 個小程式的平均執行時間和 C 相比](../images/languages.zh-TW.svg)

圖中是每一種都有的 12 個程式；表格另外包含 `binarytrees`。

十三個小程式，每種語言都用相同的演算法和資料。數字是 C 的幾倍時間，越小越好；最快的，以及和它相差 5% 以內的，用粗體標示。

| 程式 | NoSorryPy | Numba 0.64 | Node.js 22 | PyPy 3.11 | CPython 3.14 |
|---|--:|--:|--:|--:|--:|
| fib：呼叫函數 | **0.82** | 1.71 | 3.77 | 3.33 | 30.5 |
| collatz：整數 | 1.10 | **0.74** | 1.36 | 1.61 | 34.3 |
| nqueens：位元、遞迴 | 1.76 | **1.67** | 3.38 | 15.2 | 117 |
| fannkuch：整數 list | **1.04** | **1.01** | 1.15 | 2.23 | 17.0 |
| nsieve：旗標 list | **1.01** | **0.97** | 1.56 | 6.67 | 24.3 |
| mandelbrot：浮點數 | **0.99** | **0.99** | 1.05 | 1.18 | 37.0 |
| nbody：浮點數物件 | **1.04** | 1.10 | 1.11 | 3.10 | 60.3 |
| spectral：浮點數、呼叫 | 2.30 | **2.18** | **2.25** | 6.93 | 192 |
| matmul：list 裡的 list | **1.00** | **0.96** | 2.46 | 2.12 | 52.7 |
| levenshtein：字串 | 1.18 | **0.75** | 2.53 | 6.42 | 104 |
| quicksort：list、遞迴 | **1.14** | **1.13** | 1.48 | 1.75 | 12.4 |
| binarytrees：大量小物件 | **0.24** | – | 0.55 | 0.50 | 8.14 |
| wordcount：字串 dict | **1.23** | 33.7 | 3.34 | 3.80 | 5.51 |
| 不含 binarytrees 的幾何平均 | 1.17 | 1.50 | 1.92 | 3.44 | 37.6 |

**`binarytrees`** 會大量建立又丟棄小樹。C 版對每個節點各呼叫一次 `malloc` 和 `free`。NoSorryPy 證明整棵樹可以一起消失，一步就收回記憶體，原始碼沒有改。在 C 裡手動做同樣的事大約 1.2 ms，NoSorryPy 大約 2 ms。

**我們輸在哪裡：** Numba 在 `collatz` 和 `levenshtein` 比較快。PyPy 沿著很長的物件鏈走時比較快：把一個 linked list 建好、反轉、加總（`b_linkedlist.py`，不在表中），它要 1.3 ms，NoSorryPy 1.5，C 2.2。PyPy 在三個官方程式也贏：`deltablue`、`richards`，以及差一點點的 `scimark_sor`。`deltablue` 的物件互相指成環，又掛在模組變數上，只能交給 CPython 的垃圾回收。

關於其他幾種：

- **Node.js** 和 **PyPy** 不需要型別標註。JavaScript 的整數只有在 2⁵³ 以內才精確。
- **Numba** 是為 NumPy 陣列上的數值計算設計的編譯器。我們照它使用者的習慣，把程式改寫成用陣列。整數超過 64 位元時它會無聲地繞回；我們會報錯，精確模式則給出 Python 的答案。字串 dict 不是它的專長。`binarytrees` 沒有寫 Numba 版。
- **PyPy** 和 **CPython** 執行的檔案和 NoSorryPy 相同。
- 每一種都有時間暖機，取最快的一次。不含編譯時間。所有答案都和 C 相同。

在上面 21 個官方程式中，NoSorryPy 平均是 PyPy 的 2.4 倍快（幾何平均）。17 項較快；`deltablue`、`scimark_sor`、`richards` 慢 13% 到 46%，`richards_super` 在量測誤差內相同。

```bash
NODE=node PYPY=pypy3 python benchmarks/languages/compare.py
```

## 編譯也要時間

| | |
|---|---|
| 第一次使用，一個小函數 | 約 8 秒，多半是編譯 C 執行環境 |
| 新的小函數 | 不到一秒 |
| 幾百行，精確模式 | 0.4 到 12 秒 |
| 之後的執行，幾百行的程式 | 0.1 到 3.5 秒 |
| 用 `python -m fastpy.core run` 啟動程式 | 比 `python` 多約 30 ms |

機器碼會存在快取裡。原始碼的分析在每個行程都會重做，之後的執行仍需要的時間就是花在這裡。

## 讓程式更快

1. **先問是什麼拖慢了它**：`python -m fastpy.core explain prog.py 參數` 會執行一次程式，再逐個 `@native` 函數列出：迴圈裡仍由 Python 做的是哪幾行、哪些 list 與 dict 轉換比使用還花時間、哪些呼叫最後由 Python 做完，以及沒有編譯的函數和原因。加上 `--threads` 會再說明函數為什麼拿著 GIL。
2. **編譯整個迴圈，不要只編譯迴圈裡呼叫的函數。** 從 Python 呼叫編譯的函數，代價和一般的 Python 呼叫差不多。
3. **讓編譯的函數建立 list。** 從 Python 傳來的一般 `list` 每次呼叫都要轉換，每一項約 10 ns；`@native` 函數做出來的 list 直接使用。資料很大時，用陣列配 [`buffer`](buffers.md)。
4. **內層迴圈用到的物件，用 `@native` 類別**，不要用一般的類別。
5. **避免 `object`** 和沒有型別的參數：那些由 Python 處理。
6. **試試前提**：`python -m fastpy.core suggest prog.py`，見[檢查與證明](checking-and-proving.md#前提你知道而編譯器不知道的事)。
7. **同時有好幾份工作？** 用[執行緒](threads.md)。

量測時，先讓函數執行一次再開始計時。單一小迴圈差 10% 到 30%，可能只是機器碼在記憶體裡的位置不同；C 也會這樣。
