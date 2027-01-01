"""pytest with everything imported compiled.   pyt.py i|c pytest-arguments..."""
import sys
if sys.argv[1] == "c":
    from fastpy.core import hook
    hook.activate()
import pytest
sys.exit(pytest.main(["-q", "-c", "/dev/null", "--rootdir=/tmp", "--noconftest", "-p", "no:cacheprovider", "--no-header", "-rfE", "--tb=line", *sys.argv[2:]]))
