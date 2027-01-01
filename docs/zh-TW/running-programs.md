# 執行程式的幾種方式

[English](../running-programs.md) | **繁體中文**

| | 程式要改什麼 | 什麼會變快 |
|---|---|---|
| 在單一函數上寫 [`@native`](#在單一函數上寫-native) | 每個函數一行 | 那些函數，往往快很多 |
| [`python -m fastpy`](#已經有標註的程式) | 不用改 | 所有有標註的函數 |
| [`python -m fastpy.core run`](#沒有標註的整個程式) | 不用改 | 很少：全部會編譯，但沒有型別可用 |
| [我們自己的 CPython](#我們自己的-cpython) | 不用改 | 同上，適用於你執行的所有程式 |

## 在單一函數上寫 `@native`

見[開始使用](getting-started.md)。這是一般的用法。

## 已經有標註的程式

```bash
python -m fastpy script.py 參數
```

等於在模組層級、參數全部有標註的每個函數上寫 `@native`。

## 沒有標註的整個程式

每個模組在匯入時編譯：你自己的、用到的套件、標準函式庫都是。原始碼不變。

```bash
python -m fastpy.core run script.py 參數
```

```bash
python -m fastpy.core run -m 模組名稱
```

第一次執行很慢，因為全部都要編譯：幾行的程式也要約 6 秒。可以事先編譯，並做完整的最佳化：

```bash
python -m fastpy.core build -j 4 stdlib numpy app/
```

**不要期待這樣會變快。** 沒有型別時，速度和 CPython 差不多：從慢幾個百分點，到簡單迴圈快 30%，啟動也稍慢。好處是用同一種方式執行所有程式，而其中有型別的函數很快。

相容性：230 個 PyPI 套件、Django 的 19,749 項測試，結果都和直譯器相同。traceback、除錯器、`sys._getframe`、logging 照常運作。見[狀態](status.md)。

## uv 專案

```bash
uv python pin 3.14
```

```bash
uv add git+https://github.com/tjwei/NoSorryPy
```

之後就能使用 `@native`；`uv run python -m fastpy.core run main.py` 則會編譯全部。

## 我們自己的 CPython

CPython 3.14.11，加上五個小修改，並內建編譯器。用它啟動的程式都會編譯。

```bash
bash cpython/build.sh
```

```bash
bash cpython/install.sh
```

在下載的原始碼裡執行。第一行從 python.org 下載原始碼並建置，約一分鐘；第二行編譯標準函式庫，約一分半。需要建置 CPython 所需的一般開發套件。

在 uv 專案裡使用：

```bash
uv python pin /path/to/NoSorryPy/.cache/cpython/own/py/bin/python3.14
```

路徑會寫進 `.python-version`，所以不要分享那個檔案。

- 套件在第一次匯入時編譯。
- 關掉編譯器：`FASTPY=0`，或 `python -X fastpy=0`。
- 看編譯了什麼：`FASTPY_REPORT=1`。

和沒有修改的 CPython 相比：在呼叫途中才開啟的除錯器也能看到一切，遞迴可以更深。建置時沒有用 PGO 和 LTO，所以直譯的部分比發行版的 Python 慢。

## 把型別放在另外的檔案

想讓套件裡的函數變成原生、又不改套件，可以寫在 `HINTS/套件/模組.pyi`，再設 `FASTPY_HINTS=HINTS`：

```python
# hints/yt_dlp/aes.pyi
def sub_bytes(data: list[int]) -> list[int]: ...
```

用 `python -m fastpy.core run` 啟動程式時，檔案裡參數全部有標註的函數會用原生型別編譯。例子在 [`fastpy/hints`](../../fastpy/hints)。
