#!/bin/bash
# Builds our CPython 3.14: the official source and the patches in patches/, in order.
#   bash cpython/build.sh [DIRECTORY]      (default: .cache/cpython/own; the Python is in DIRECTORY/py; then install.sh puts the compiler in)
#   JOBS=4  PLAIN=1 (without patches: what the tests are compared with)
set -e
here=$(cd "$(dirname "$0")" && pwd); cache=$here/../.cache/cpython; mkdir -p "$cache/dl"; cache=$(cd "$cache" && pwd)
version=3.14.11; sha=700b6544c39dab58dcde2d9358e77a3408995aa1bf9fa6eb51105432fe4e6335
to=${1:-$cache/own}; tar=$cache/dl/Python-$version.tar.xz
[ -f "$tar" ] || curl -fsSL -o "$tar" "https://www.python.org/ftp/python/$version/Python-$version.tar.xz"
echo "$sha  $tar" | sha256sum -c --quiet
mkdir -p "$to"; to=$(cd "$to" && pwd)
[ ! -e "$to/src" ] || { echo "$to/src exists: remove it to build again" >&2; exit 1; }
mkdir "$to/src"; tar -xf "$tar" -C "$to/src" --strip-components=1; cd "$to/src"
[ -n "$PLAIN" ] || for p in "$here"/patches/*.patch; do echo "$(basename "$p")"; patch -p1 -s --fuzz=0 < "$p"; done
./configure --prefix="$to/py" --with-computed-gotos > "$to/configure.log" 2>&1
make -j"${JOBS:-4}" > "$to/make.log" 2>&1
make install > "$to/install.log" 2>&1
"$to/py/bin/python3.14" -VV
