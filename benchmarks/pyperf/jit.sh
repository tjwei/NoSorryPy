#!/bin/bash
# jit.sh [python] [tag]: the official programs on CPython (default: 3.14) with its own JIT off and on (PYTHON_JIT), same settings as measure.sh; both runs of a program share a core
# for 3.15: jit.sh .cache/pyperf/venv315/bin/python _315
[ -n "$1" ] && PY=$(realpath -s "$1"); T=$2
cd "$(dirname "$0")"; O=$(realpath ../../.cache/pyperf/out); V=$(realpath -s ../../.venv/bin/python); PY=${PY:-$V}; mkdir -p $O/jit0$T $O/jit1$T
SRC=$($V -c "import check; print(check.OFFICIAL)"); all=(ported/bm_*)
for s in 0 1 2 3; do ( for i in "${!all[@]}"; do [ $((i%4)) = $s ] || continue; b=$(basename ${all[$i]}); for j in 0 1; do rm -f $O/jit$j$T/$b.json
  PYTHON_JIT=$j $PY $SRC/$b/run_benchmark.py --fast --inherit-environ PYTHON_JIT --affinity $((12+s)) -o $O/jit$j$T/$b.json > $O/jit$j$T/$b.log 2>&1 || echo "$b jit=$j failed: $(tail -1 $O/jit$j$T/$b.log)"; done; done ) & done; wait
