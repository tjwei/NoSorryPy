| benchmark | CPython ms | PyPy ms | fastpy ms | fastpy vs CPython | fastpy vs PyPy |
|---|--:|--:|--:|--:|--:|
| scimark_sor | 55.5 | 0.444 | 0.417 | 132.97 | 1.06 |
| scimark_fft | 132 | 2.58 | 1.04 | 127.42 | 2.49 |
| scimark_sparse_mat_mult | 1.87 | 0.0405 | 0.0161 | 116.38 | 2.52 |
| scimark_lu | 42.5 | 0.455 | 0.527 | 80.64 | 0.86 |
| spectral_norm | 50.2 | 1.89 | 0.726 | 69.06 | 2.6 |
| quadtree_nbody | 419 | 78.2 | 12.4 | 33.69 | 6.28 |
| richards_super | 24 | 0.788 | 0.855 | 28.12 | 0.92 |
| scimark_monte_carlo | 28.5 | 1.61 | 1.06 | 26.78 | 1.51 |
| richards | 20.5 | 0.737 | 0.802 | 25.55 | 0.92 |
| raytrace | 137 | 5.3 | 8.21 | 16.72 | 0.65 |
| nbody | 47.2 | 5.16 | 3.34 | 14.11 | 1.54 |
| chaos | 27.8 | 2.66 | 2.34 | 11.86 | 1.13 |
| float | 35.3 | 7.99 | 3.2 | 11.03 | 2.5 |
| hexiom | 2.78 | 0.752 | 0.305 | 9.11 | 2.47 |
| deltablue | 1.44 | 0.138 | 0.17 | 8.5 | 0.81 |
| fannkuch | 189 | 46.4 | 33.8 | 5.59 | 1.37 |
| go | 62.7 | 39.9 | 11.3 | 5.53 | 3.52 |
| nqueens | 42.8 | 12.3 | 12.1 | 3.52 | 1.02 |
| generators | 19.7 | 15.6 | 9.49 | 2.08 | 1.65 |
| meteor_contest | 56.7 | 28.6 | 52.3 | 1.08 | 0.55 |
| pidigits | 124 | 102 | 124 | 1.0 | 0.83 |
| **geomean** | | | | **14.9** (21) | **1.45** (21) |

PyPy vs CPython on the same 21: 10.3x; fastpy faster than PyPy on 14 of 21; 124 benchmarks in the CPython run
