"""Run one official test module and write {test id: outcome}.   one.py NAME OUT [hook]"""
import faulthandler
import json
import os
import sys
import time
faulthandler.enable()
name, out = sys.argv[1:3]
if "hook" in sys.argv[3:]:
    from fastpy.core import hook
    hook.activate()
import test
import unittest
TESTS = os.environ["PYTESTS"]
test.__path__.append(TESTS)
from test import support
support.verbose = 0
import warnings
warnings.simplefilter("ignore")
res = {}


class R(unittest.TestResult):
    def startTest(self, t):
        super().startTest(t)
        self.ok = None
        with open(out + ".now", "w") as f:
            f.write(t.id())

    def stopTest(self, t):
        res[t.id()] = self.ok or "ok"
        super().stopTest(t)

    def addError(self, t, e):
        super().addError(t, e)
        self.ok = "error " + self.errors[-1][1]
        if not hasattr(t, "_testMethodName"):
            res[t.id()] = self.ok

    def addFailure(self, t, e):
        super().addFailure(t, e)
        self.ok = "fail " + self.failures[-1][1]

    def addSkip(self, t, r):
        super().addSkip(t, r)
        self.ok = "skip"
        res[t.id()] = "skip"

    def addSubTest(self, t, s, e):
        super().addSubTest(t, s, e)
        if e:
            self.ok = "sub " + (self.failures + self.errors)[-1][1]


t = time.time()
os.chdir(os.environ.get("TMPDIR", "/tmp"))
try:
    suite = unittest.defaultTestLoader.loadTestsFromName("test." + name)
    suite.run(R())
except BaseException as e:
    import traceback
    res["load"] = "error " + traceback.format_exc()
res["time"] = time.time() - t
if "hook" in sys.argv[3:]:
    from fastpy.core import module
    res["stats"] = {**module.stats, "attached": module.runtime().attached(), "failed": hook.failed}
with open(out, "w") as f:
    json.dump(res, f)
sys.stdout.flush()
os._exit(0)
