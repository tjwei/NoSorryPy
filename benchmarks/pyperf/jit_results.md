| benchmark | 3.14 ms | 3.14 JIT ms | 3.15 ms | 3.15 JIT ms | fastpy ms | 3.15 JIT vs 3.15 | fastpy vs 3.15 JIT |
|---|--:|--:|--:|--:|--:|--:|--:|
| richards_super | 23 | 20.8 | 24.2 | 13.7 | 0.855 | 1.76 | 16.04 |
| richards | 20.3 | 18.8 | 21.5 | 12.5 | 0.802 | 1.72 | 15.56 |
| scimark_lu | 42.8 | 43.6 | 46.9 | 33.2 | 0.527 | 1.41 | 62.96 |
| spectral_norm | 49 | 48.7 | 46.6 | 36 | 0.726 | 1.30 | 49.54 |
| nbody | 45.6 | 50.6 | 44.4 | 35.6 | 3.34 | 1.25 | 10.64 |
| float | 33.4 | 33.3 | 39.7 | 32.2 | 3.2 | 1.24 | 10.04 |
| scimark_fft | 142 | 138 | 140 | 118 | 1.04 | 1.18 | 114.08 |
| fannkuch | 188 | 205 | 188 | 166 | 33.8 | 1.13 | 4.92 |
| scimark_sor | 55.8 | 57 | 53 | 47.5 | 0.417 | 1.12 | 113.88 |
| scimark_monte_carlo | 29.3 | 31.2 | 31.7 | 28.8 | 1.06 | 1.10 | 27.06 |
| scimark_sparse_mat_mult | 1.94 | 1.96 | 2.16 | 1.98 | 0.0161 | 1.09 | 122.67 |
| nqueens | 43.6 | 46.7 | 42.9 | 39.4 | 12.1 | 1.09 | 3.24 |
| quadtree_nbody | 435 | 438 | 453 | 426 | 12.4 | 1.06 | 34.20 |
| meteor_contest | 55.1 | 58.3 | 56 | 53.6 | 52.3 | 1.04 | 1.02 |
| hexiom | 2.71 | 2.91 | 2.89 | 2.78 | 0.305 | 1.04 | 9.11 |
| deltablue | 1.45 | 1.52 | 1.54 | 1.49 | 0.17 | 1.03 | 8.77 |
| go | 59.3 | 69.7 | 56.2 | 55.5 | 11.3 | 1.01 | 4.89 |
| pidigits | 122 | 123 | 136 | 136 | 124 | 1.00 | 1.10 |
| chaos | 28 | 28.2 | 27.5 | 28.9 | 2.34 | 0.95 | 12.33 |
| raytrace | 127 | 129 | 121 | 130 | 8.21 | 0.93 | 15.79 |
| generators | 14.9 | 15 | 16.2 | 18.1 | 9.49 | 0.89 | 1.91 |
| **geomean** (21) | | | | | | **1.14** | **13.2** |

- jit1 is 0.97x as fast as jit0; faster by >2% on 3, slower by >2% on 9
- jit0_315 is 0.97x as fast as jit0; faster by >2% on 5, slower by >2% on 11
- jit1_315 is 1.14x as fast as jit0_315; faster by >2% on 16, slower by >2% on 3
- jit1_315 is 1.11x as fast as jit0; faster by >2% on 13, slower by >2% on 5
- jit1_315 is 1.14x as fast as jit1; faster by >2% on 15, slower by >2% on 3
- pypy is 9.07x as fast as jit1_315; faster by >2% on 21, slower by >2% on 0
- fastpy is 15.02x as fast as jit0_315; faster by >2% on 21, slower by >2% on 0
- fastpy is 13.16x as fast as jit1_315; faster by >2% on 21, slower by >2% on 0
- run-to-run spread, worst: jit0 generators 11%, jit1 generators 6%, jit0_315 generators 7%, jit1_315 generators 9%, pypy go 15%, fastpy scimark_sor 5%
