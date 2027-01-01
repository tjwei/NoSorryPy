#!/bin/bash
# matrix.sh <config>...: run every benchmark under each configuration, one at a time, pinned to a core.
cd "$(dirname "$0")"; mkdir -p results
PYPY=${PYPY:-$HOME/.local/share/uv/python/pypy-3.11.13-linux-x86_64-gnu/bin/pypy3}; PY=/usr/bin/python3.14; T=${T:-0.4}
for c in "$@"; do
  : > results/$c.jsonl
  if [ $c = c ]; then gcc -O2 -ffp-contract=off -o ../.cache/ref ref.c -lm && taskset -c ${CORE:-6} ../.cache/ref > results/c.jsonl; continue; fi
  for b in $(cat list.txt); do
    case $c in
      cpython)    env FASTPY_MODE=off taskset -c ${CORE:-6} $PY one.py $b $T;;
      cpython-jit) env FASTPY_MODE=off PYTHON_JIT=1 taskset -c ${CORE:-6} $PY one.py $b $T;;
      pypy)       env FASTPY_MODE=off taskset -c ${CORE:-6} $PYPY one.py $b 1;;
      cython)     env FASTPY_MODE=off BENCH_DIR=../.cache/cy taskset -c ${CORE:-6} $PY one.py $b $T;;
      nodirect)   env FASTPY_MODE=native FASTPY_NO_DIRECT=1 taskset -c ${CORE:-6} $PY one.py $b $T;;
      *)          env FASTPY_MODE=$c taskset -c ${CORE:-6} $PY one.py $b $T;;
    esac >> results/$c.jsonl 2> results/$c.$b.err || echo "$c $b FAILED: $(tail -1 results/$c.$b.err)"
    [ -s results/$c.$b.err ] || rm -f results/$c.$b.err
  done
done
