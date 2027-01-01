# NumPy 與 buffer

[English](../buffers.md) | **繁體中文**

用 `buffer[...]`，編譯的函數就能直接使用 NumPy 陣列、`bytes`、`bytearray`、`array.array`、`memoryview`、`mmap` 的記憶體。不會複製，寫入的內容就在原本的物件裡。

```python
import numpy as np
from fastpy import native, buffer, u8, f32


@native
def threshold(img: buffer[f32, 2], out: buffer[u8, 2], limit: float = 0.5) -> None:
    h, w = img.shape
    for y in range(h):
        for x in range(w):
            out[y, x] = 255 if img[y, x] > limit else 0


img = np.array([[0.2, 0.7], [0.9, 0.1]], np.float32)
out = np.zeros((2, 2), np.uint8)
threshold(img, out)
print(out.tolist())
```

```text
[[0, 255], [255, 0]]
```

1000 × 1500 點的圖片花 0.12 ms。

## 型別

`buffer[T]` 是一維，`buffer[T, 2]` 是二維，最多四維。

`T` 可以是 `i8 u8 i16 u16 i32 u32 i64 u64 f32 f64`、`int`（同 `i64`）、`float`（同 `f64`）或 `bool`。讀出來是一般的 64 位元數字。

## 可以做什麼

- `b[i]`、`b[i, j]`、指派、`+=`、`len(b)`、`b.shape`
- 一維時還有 `for x in b` 和 `b[lo:hi]`，後者是同一塊記憶體
- 傳給其他 `@native` 函數

有間隔的陣列也可以，例如 `a[::2]` 或轉置過的；會另外編譯一個版本。

## 錯誤

- 索引超出範圍會拋 `IndexError`；負的索引從尾端算起。
- 放不進元素的數字會拋 `ValueError`，不會截斷。
- 元素型別不同、維度不同、要寫入唯讀的物件，都會在函數開始前拋出錯誤。

## 限制

- 函數不能回傳 buffer，也不能自己建立：請在外面建好陣列再傳進來。
- 沒有帶間隔的切片、不能指派給切片、不能用 `a[i]` 取一整列。
- 只能是模組層級的函數，不能是方法。
- 這類函數的機器碼不會保存，每個行程都要重新編譯。

## 速度

毫秒，`benchmarks/buffer_bench.py`，2026 年 12 月：

| | Python | NumPy | `buffer` | C，`-O2` |
|---|--:|--:|--:|--:|
| 位元組加總 | 1.63 | 0.046 | 0.004 | 0.039 |
| CRC-32 | 11.9 | – | 0.311 | 0.311 |
| 彩色轉灰階 | 8.12 | 0.214 | 0.036 | 0.043 |
| 模糊 | 15.2 | 0.116 | 0.017 | 0.094 |
| 矩陣乘法 | 82.8 | 0.011（BLAS） | 0.425 | 0.480 |
| 最近點對 | 39.1 | – | 0.178 | 0.196 |
| 誤差擴散 | 31.6 | – | 0.482 | 0.920 |

`buffer` 使用處理器的所有指令，C 那一欄沒有。NumPy 在 BLAS 裡已經有的運算，請直接用 NumPy。
