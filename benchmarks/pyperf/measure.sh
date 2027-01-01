#!/bin/bash
# the annotated ports under pyperf --fast, 4 shards on pinned cores (the same settings as the CPython baseline)
cd "$(dirname "$0")"; O=../../.cache/pyperf/out/fastpy; mkdir -p $O; PY=../../.venv/bin/python
export PYTHONPATH=$(realpath ../..)
all=(ported/bm_*)
for s in 0 1 2 3; do ( for i in "${!all[@]}"; do [ $((i%4)) = $s ] || continue; b=$(basename ${all[$i]}); rm -f $O/$b.json
  $PY ${all[$i]}/run_benchmark.py --fast --inherit-environ PYTHONPATH --affinity $((12+s)) -o $O/$b.json > $O/$b.log 2>&1 || echo "$b failed"; done ) & done; wait
