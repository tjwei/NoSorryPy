# 在 uv 專案裡使用

有兩種用法。第一種是目標，第二種給不想換 Python 的人。

## 一、用我們自己的 Python

所有程式一律編譯後執行，專案設定不用改。

```bash
bash cpython/build.sh
```

```bash
bash cpython/install.sh
```

第一行從官方原始碼加上[我們的修改](own-cpython.md)建出 CPython 3.14.11（約一分鐘）；第二行把編譯器放進它的標準函式庫，並把標準函式庫全部編好（約一分半）。

在專案裡指定它：

```bash
uv python pin 路徑/NoSorryPy/.cache/cpython/own/py/bin/python3.14
```

之後 `uv add`、`uv sync`、`uv run` 照常使用。路徑會寫進 `.python-version`，所以這個檔案不適合放進要分享的 repo；uv 的版本檔不接受自訂名稱。

- 第三方套件第一次匯入時編譯，結果存在 `~/.cache/fastpy`，之後直接載入。
- 暫時不編譯：環境變數 `FASTPY=0`，或 `python -X fastpy=0`。
- 看編譯了什麼：`FASTPY_REPORT=1`。
- 原生 `int`：`from fastpy import native` 直接可用，不必加相依套件。
- 自帶的 LLVM 放在私有目錄，專案可以另外裝自己的 `llvmlite`（例如給 numba 用），兩者互不影響。

## 二、當一般套件安裝

在沒改過的 CPython 3.14 上：

```bash
uv add 路徑/NoSorryPy
```

`@native` 立刻可用。要讓整個程式編譯後執行，用 `python -m fastpy.core run main.py`。執行階段需要 `gcc` 編一次 C 程式（第一種用法已經編好）。

少了 CPython 的修改，差別是：編譯過的函式不能送到子直譯器；除錯器在例外發生的途中才開啟時，會漏掉那一層之後的事件；很深的遞迴會較早用完 C stack；`sys.monitoring` 會把編譯過的函式多報一次「C 函式返回」。
