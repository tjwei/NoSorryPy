# 參考

[English](../reference.md) | **繁體中文**

## 指令

| 指令 | |
|---|---|
| `python -m fastpy 檔案 [參數]` | 執行程式；標註完整的函數當成有 `@native` 編譯 |
| `python -m fastpy.core run 檔案 [參數]` | 執行程式，每個模組都編譯 |
| `python -m fastpy.core run -m 模組 [參數]` | 同上，對象是模組 |
| `python -m fastpy.core build [-j N] 名稱…` | 事先編譯並最佳化套件、檔案、目錄或 `stdlib` |
| `python -m fastpy.core check 檔案…` | 不執行，列出錯誤 |
| `python -m fastpy.core explain [--threads] [--json] 檔案\|-m 模組 [參數]` | 執行一次，說明 `@native` 函數為什麼沒變快 |
| `python -m fastpy.core suggest [--write] 檔案 [參數]` | 執行一次，找出能加速的前提 |
| `python -m fastpy.core.infer 檔案` | 印出加上型別的程式 |
| `python -m fastpy.core ir 檔案` | 看編譯的中間階段；也可以是 `llvm`、`llvm-opt`、`c` |
| `python -m fastpy.theorems` | 列出定理 |
| `python -m fastpy.theorems check [名稱…]` | 重新證明並量測（需要 Lean 4） |
| `python -m fastpy.theorems prove 檔案…` | 哪些函數沒有副作用 |

`check` 的選項：

| 選項 | |
|---|---|
| `--mode 名稱,名稱…` | 對每個函數要求這些保證 |
| `--only 函數,類別.方法…` | 只看這些 |
| `--lines 起-迄` | 只看這幾行（`no_python`、`no_gil`、`known_types`） |
| `--assume "f: 0 <= n < 1000"` | 前提，不用改檔案 |
| `--native` | 沒有用到 `fastpy` 的檔案也檢查原生程式的型別 |
| `--lean` | 讓 Lean 檢查證明 |
| `--json` | 給其他工具讀的輸出 |

## 在程式裡

| `from fastpy import …` | |
|---|---|
| `native` | 編譯函數或類別 |
| `jit` | 同上，整數沒有上限 |
| `buffer` | [參數型別](buffers.md)：別的物件的記憶體 |
| `i8 i16 i32 i64 u8 u16 u32 u64 f32 f64` | 固定寬度的數字 |
| `no_python`、`no_gil`、`known_types` | `with no_gil:` 對某幾行要求保證 |

| `@native(…)` 的選項 | |
|---|---|
| `no_side_effect`、`no_python`、`no_gil`、`known_types`、`thread_safe`、`parallel`、`consistent` `=True` | [保證](checking-and-proving.md#要求保證)；證不出來時拋 `NotProved` |
| `assume="…"` | [前提](checking-and-proving.md#前提你知道而編譯器不知道的事) |

在模組開頭寫 `__fastpy_exact__ = True` 開啟[精確模式](language.md#精確模式)。

## 環境變數

| 變數 | |
|---|---|
| `FASTPY_MODE=off` | 不編譯：`@native` 沒有作用 |
| `FASTPY_VERBOSE=1` | 說明哪些函數留在直譯器、原因是什麼 |
| `FASTPY_REPORT=1` | 搭配 `core run`：結束時說明編譯了什麼 |
| `FASTPY_FREE=off` | 永遠不放開 GIL |
| `FASTPY_SOLO=off` | 拿著 GIL 執行時，不讓呼叫使用自己的記憶體 |
| `FASTPY_REGION=off` | 物件逐一釋放，即使已證明可以一起歸還 |
| `FASTPY_HAND=off` | 一律計數，即使變數可以把自己的參考直接交給下一個 |
| `FASTPY_TWIN=off` | 不為迴圈準備處理意外情況的第二份 |
| `FASTPY_THREADS=N` | 平行迴圈的執行緒數 |
| `FASTPY_PARALLEL=1` | 證得出來的迴圈全部平行執行 |
| `FASTPY_ASSUME="f: n > 0; g: k < 9"` | 前提，不用改檔案 |
| `FASTPY_CACHE=目錄` | 編譯結果的位置；預設 `~/.cache/fastpy`，在下載的原始碼裡是 `.cache` |
| `FASTPY_CACHE_MB=1000` | 超過這個大小時，刪除最久沒用到的 |
| `FASTPY_NOTES=off` | 不記住哪些函數無法編譯，每個行程都重新確認 |
| `FASTPY_HINTS=目錄` | [另外存放的型別](running-programs.md#把型別放在另外的檔案) |
| `FASTPY_SKIP=a,b`／`FASTPY_ONLY=a,b` | 搭配 `core run`：不編譯這些套件／只編譯這些 |
| `FASTPY_STRICT=1` | 編譯器本身失敗時當成錯誤，不只是警告 |
| `FASTPY_CONJECTURES=1` | 使用還沒證明的規則 |
| `FASTPY_CC=gcc` | 編譯執行環境用的 C 編譯器 |
| `FASTPY_CPU=generic` | 用到 `buffer` 的函數：不使用這個處理器特有的指令 |
| `FASTPY=0` | 我們自己的 CPython：不編譯（或 `python -X fastpy=0`） |

其他變數用來關掉個別最佳化或檢查編譯器本身，說明在原始碼用到它們的地方，以及[設計紀錄](../../design/README.md)。
