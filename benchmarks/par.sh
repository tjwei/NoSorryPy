#!/bin/bash
# par.sh <config>: like matrix.sh for one configuration, sharded over 4 pinned physical cores
cd "$(dirname "$0")"; c=$1; T=${T:-0.3}; PY=/usr/bin/python3.14; M=$c; O=
case $c in cpython) M=off;; pypy) M=off; PY=$HOME/.local/share/uv/python/pypy-3.11.13-linux-x86_64-gnu/bin/pypy3; T=1;; *-O3) M=${c%-O3}; O=-O3;; esac
i=0; pids=
for core in 3 5 7 9; do
  ( j=0; for b in $(cat list.txt); do [ $((j++ % 4)) = $i ] && { env ${O:+FASTPY_OPT=$O} FASTPY_MODE=$M taskset -c $core timeout 100 $PY one.py $b $T 2>results/$c.$b.err || echo "$c $b FAILED: $(tail -1 results/$c.$b.err)" >&2; [ -s results/$c.$b.err ] || rm -f results/$c.$b.err; }; done > results/.$c.$i ) & i=$((i+1))
done; wait
cat results/.$c.[0-3] > results/$c.jsonl; rm results/.$c.[0-3]
