# 來自其他專案的部分

| 這裡的檔案 | 來源 | 授權 |
|---|---|---|
| `benchmarks/untyped/official*`、`benchmarks/pyperf/ported`，以及 `benchmarks/pyperf/ref_official.c` 所對照的程式 | [pyperformance](https://github.com/python/pyperformance) 1.14.0，`ported` 與 `official-exact` 是加上標註的版本 | [MIT](pyperformance.txt)；個別檔案開頭另有作者說明 |
| `cpython/patches/*.patch` | 對 [CPython](https://github.com/python/cpython) 3.14 原始碼的修改，含少量原始碼 | [PSF](CPython.txt) |
| `fastpy/stdlib/` | 依 CPython 標準函式庫的 `base64`、`difflib`、`heapq` 改寫 | [PSF](CPython.txt) |
| `examples/patches/google_crc32c.diff` | google-crc32c | [Apache-2.0](google-crc32c.txt) |
| `examples/patches/hpack.diff` | hpack | [MIT](hpack.txt) |
| `examples/patches/pypdf.diff` | pypdf | [BSD-3-Clause](pypdf.txt) |

這些部分維持原本的授權與版權聲明；其中的修改也依同一授權提供。

其餘是本專案自己的程式，採用 [Apache License 2.0](../LICENSE)。

沒有放進這個專案、但安裝時會另外下載的：CPython 原始碼（PSF）與 llvmlite（BSD-2-Clause，內含 LLVM）。
