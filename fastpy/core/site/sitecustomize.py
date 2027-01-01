"""On sys.path, this turns the compiler on in every Python process with FASTPY_HOOK=1."""
import os
if os.environ.get("FASTPY_HOOK") == "1":
    from fastpy.core import hook
    hook.activate()
