#!/bin/bash
# Django's own test suite with a Python that has the compiler built in: interpreted (0) or compiled (1); no network, changes to the files are thrown away.
#   django.sh PYTHON DJANGO_SOURCE 0|1 OUTPUT [test labels]
py=$1; src=$(realpath "$2"); way=$3; out=$(realpath -m "$4"); shift 4; root=$(cd "$(dirname "$0")/../.." && pwd); cache=$root/.cache/pkgs/compiled_own; mkdir -p "$cache"
exec bwrap --ro-bind / / --dev /dev --proc /proc --tmpfs /tmp --tmpfs /run/user --tmpfs "$HOME" --ro-bind "$root" "$root" --overlay-src "$src" --tmp-overlay "$src" --bind "$cache" "$cache" \
  --unshare-net --unshare-pid --unshare-ipc --die-with-parent --chdir "$src/tests" \
  env -i PATH=/usr/bin:/bin HOME=/tmp LANG=C.UTF-8 PYTHONPATH="$src" PYTHONHASHSEED=0 PYTHONDONTWRITEBYTECODE=1 FASTPY="$way" FASTPY_CACHE="$cache" ${FASTPY_REPORT:+FASTPY_REPORT=1} \
  "$py" runtests.py --settings=test_sqlite --parallel="${JOBS:-1}" -v2 "$@" > "$out" 2>&1
