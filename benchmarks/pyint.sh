#!/bin/bash
# Ablation: identical programs and native containers, but ints (loop indices included) keep Python semantics.
cd "$(dirname "$0")"; rm -f results/.pyint.*
i=0; for core in 3 6 9 12; do ( j=0; for b in $(cat list.txt); do [ $((j++ % 4)) = $i ] && { FASTPY_INT=python FASTPY_MODE=native taskset -c $core timeout 60 python3 one.py $b 0.25 2>results/pyint.$b.err || echo "pyint $b: $(tail -1 results/pyint.$b.err)" >&2; }; done > results/.pyint.$i ) & i=$((i+1)); done; wait
cat results/.pyint.* > results/pyint.jsonl; rm -f results/.pyint.*; find results -name '*.err' -size 0 -delete
