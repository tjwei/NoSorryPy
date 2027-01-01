# NumPy and buffers

**English** | [繁體中文](zh-TW/buffers.md)

With `buffer[...]` a compiled function works directly on the memory of a NumPy array, `bytes`, `bytearray`, `array.array`, `memoryview` or `mmap`. Nothing is copied, and what you write is in the original.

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

A picture of 1000 × 1500 points takes 0.12 ms.

## The type

`buffer[T]` has one dimension, `buffer[T, 2]` two, up to 4.

`T` is one of `i8 u8 i16 u16 i32 u32 i64 u64 f32 f64`, `int` (the same as `i64`), `float` (`f64`) or `bool`. Items are read as ordinary 64-bit numbers.

## What you can do

- `b[i]`, `b[i, j]`, assignment, `+=`, `len(b)`, `b.shape`
- in one dimension also `for x in b`, and `b[lo:hi]`, which is the same memory
- pass it on to other `@native` functions

Arrays with steps, such as `a[::2]` or a transposed one, work too; a second version is compiled for them.

## Errors

- An index out of range raises `IndexError`; negative ones count from the end.
- A number that does not fit into the item raises `ValueError`. It is not cut off.
- Another item type, another number of dimensions, or a read-only object that would be written raises an error before the function starts.

## Limits

- A function cannot return a buffer, nor make one: create the array outside, and pass it in.
- No slices with steps, no assignment to slices, no `a[i]` for a whole row.
- Only functions at module level, no methods.
- The machine code of these functions is not kept: it is compiled again in each process.

## Speed

Milliseconds, `benchmarks/buffer_bench.py`, December 2026:

| | Python | NumPy | `buffer` | C, `-O2` |
|---|--:|--:|--:|--:|
| Sum of bytes | 1.63 | 0.046 | 0.004 | 0.039 |
| CRC-32 | 11.9 | – | 0.311 | 0.311 |
| Colour to grey | 8.12 | 0.214 | 0.036 | 0.043 |
| Blur | 15.2 | 0.116 | 0.017 | 0.094 |
| Matrix product | 82.8 | 0.011 (BLAS) | 0.425 | 0.480 |
| Closest pair | 39.1 | – | 0.178 | 0.196 |
| Error diffusion | 31.6 | – | 0.482 | 0.920 |

`buffer` uses all instructions of the processor, the C column does not. For what NumPy has ready in BLAS, use NumPy.
