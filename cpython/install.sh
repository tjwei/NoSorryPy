#!/bin/bash
# Puts the compiler into a Python made by build.sh, as part of its standard library, and compiles the library.
#   bash cpython/install.sh [DIRECTORY] [NAME]     (default: .cache/cpython/own; NAME: also a command of this name in ~/.local/bin)
set -e
here=$(cd "$(dirname "$0")" && pwd); from=${FASTPY_FROM:-$here/..}; to=$(cd "${1:-$here/../.cache/cpython/own}" && pwd)
py=$to/py/bin/python3.14; lib=$to/py/lib/python3.14
rm -rf "$lib/fastpy"; mkdir "$lib/fastpy"
(cd "$from/fastpy" && tar -c --exclude=__pycache__ .) | tar -x -C "$lib/fastpy"
uv pip install -q --python "$py" --target "$lib/fastpy/_vendor" --only-binary :all: llvmlite==0.50.0
rm -rf "$lib/fastpy/_vendor/llvmlite/tests" "$lib/fastpy/_vendor/bin"
unset PYTHONPATH PYTHONDONTWRITEBYTECODE
FASTPY=0 "$py" -m compileall -q "$lib/fastpy" || true
FASTPY=0 "$py" "$here/ready.py" "$lib/fastpy/_ready"
if [ -n "$2" ]; then mkdir -p ~/.local/bin; ln -sfn "$py" ~/.local/bin/"$2"; echo "$2 -> $py"; fi
