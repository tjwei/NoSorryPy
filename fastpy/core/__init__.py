"""fastpy.core: the new compiler pipeline.

    source --check--> typed AST --lower--> IR --passes--> LLVM or C

Each stage only knows the one before it.  The meaning of a program (where it
traps, when a reference is released) is fixed in the IR; a backend translates
instructions one by one and decides nothing.
"""
def __getattr__(name):
    if name in ("CheckFailed", "check", "load"):
        import importlib
        m = importlib.import_module(".driver", __name__)
        globals().update(CheckFailed=m.CheckFailed, check=m.check, load=m.load)
        return globals()[name]
    raise AttributeError(name)
