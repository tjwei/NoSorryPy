# run.sh PYTHON OUT [NAME...]: run each program interpreted and compiled (twice, the second with a full cache) and compare the output
py=$1; out=$2; shift 2; here=$(cd "$(dirname "$0")" && pwd); root=$here/../../..; mkdir -p $out
export PYTHONPATH=$root${EXTRA_PATH:+:$EXTRA_PATH} PYTHONHASHSEED=0 PATH=$(dirname $py):$PATH OMP_NUM_THREADS=1 PYTHONWARNINGS=ignore
[ $# = 0 ] && set -- $(cd $here; ls *.py | sed 's/\.py//')
for n; do
  t0=$(date +%s.%N); timeout 120 $py $here/$n.py > $out/$n.i 2> $out/$n.ie < /dev/null; r=$?
  t1=$(date +%s.%N); FASTPY_REPORT=1 timeout 280 $py -m fastpy.core run $here/$n.py > $out/$n.c1 2> $out/$n.ce1 < /dev/null; r1=$?
  t2=$(date +%s.%N); FASTPY_REPORT=1 timeout 120 $py -m fastpy.core run $here/$n.py > $out/$n.c 2> $out/$n.ce < /dev/null; r2=$?
  t3=$(date +%s.%N)
  cmp -s $out/$n.i $out/$n.c && cmp -s $out/$n.i $out/$n.c1 && s=same || s=DIFFERENT
  awk "BEGIN{printf \"%s: exit $r/$r1/$r2, output $s, %.2f s interpreted, %.2f first, %.2f compiled\n\", \"$n\", $t1-$t0, $t2-$t1, $t3-$t2}"
done
