#!/bin/bash
# [FUZZ=fuzz_loops] run_fuzz.sh [seeds per shard] [shards] [first seed]: parallel differential fuzzing
cd "$(dirname "$0")/.."; n=${1:-12}; s=${2:-10}; o=${3:-0}; F=${FUZZ:-fuzz}
seq 0 $((s-1)) | xargs -P "$s" -I{} sh -c "F=$F; timeout 170 python3 -X faulthandler tests/$F.py \$(($o+{}*$n)) $n 2>&1 | tail -6"
