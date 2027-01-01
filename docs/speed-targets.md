# 速度拿什麼來量

2027-01-01 決定：Django 只用來測**相容性**。它的測試每個函式只跑幾次，時間分散在啟動、資料庫與上千個小函式，量得出快慢卻看不出原因。速度用下面三組；每組各有一個對照，答案都必須與對照相同。

| 組 | 內容 | 對照 | 現況 |
|---|---|---|---|
| 1. 數值與演算法 | 官方 pyperformance 的 21 項；再加 Numba 常用的例子與 C、Rust 常用的測速程式（PolyBench 的核心、Benchmarks Game） | C（目標 3 倍內），另列 Numba、Rust | 21 項已有，平均 2.43 倍；其餘待加 |
| 2. 沒有型別的一般 Python | PyPy 也測的項目：`django_template`、`html5lib`、`mako`、`chameleon`、`genshi`、`sqlalchemy`、`sympy`、`pyflate`、`telco`、`json`、`pickle`、`logging` 等，原始碼不改 | CPython，並列出 PyPy 公布的倍數 | 待量 |
| 3. 實際專案 | 時間真的花在 Python 裡的：pypdf（解析、PNG 預測）、hpack、sympy、networkx、mpmath、pygments、markdown、html5lib、pyparsing、sqlparse、jedi（多數在 `apps_bench.py`、`popular_bench.py`） | 原版，以及小幅修改後的版本 | 已有一部分，物件模式改進後待重量 |

規則

- 實際專案要先確認：平常使用時，時間大多花在 Python 程式碼裡。在等網路、磁碟、別的程式，或平常就用 C 擴充的，不拿來代表速度。
  - yt-dlp 不算：它主要在下載，轉檔交給 FFmpeg。它只用來測相容性與啟動時間。它的純 Python AES 是沒有安裝 C 加密套件時的備用碼，只當作一個演算法程式看（歸第 1 組）。
  - google-crc32c 也一樣：平常用 C 擴充，純 Python 版是備用碼，歸第 1 組。
- 只在機器安靜時計時，不與測試同時跑；前後比較要用同一份清單。
- 第 1 組每種寫法用同樣的演算法與資料。Numba 的整數超過 64 位元會默默繞回，我們的 `exact` 不會，表中要分開列。
- PyPy 公布的倍數是以 CPython 3.11.15 為基準、在別的機器上量的，只能看大小順序。
- 慢的項目先用 `benchmarks/where.py` 找出時間花在哪裡，再決定改什麼。
