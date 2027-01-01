"""The documentation for users: every Python example runs and prints what is written below it, and every link leads somewhere.
python tests/test_docs.py

Before an example may stand  <!-- raises -->: it ends with an exception that contains the text below it;  <!-- fragment -->: it is not run.  A block ```text right after an example is its output; "..." stands for anything."""
import glob
import os
import re
import subprocess
import sys
import tempfile

TOP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAGES = [os.path.join(TOP, x) for x in ("README.md", "README.zh-TW.md")] + sorted(glob.glob(os.path.join(TOP, "docs/**/*.md"), recursive=True))
NOTES = sorted(glob.glob(os.path.join(TOP, "design/**/*.md"), recursive=True))
bad = ran = links = 0


def fail(page, what):
    global bad
    bad += 1
    print(f"FAILED {os.path.relpath(page, TOP)}: {what}")


def anchors(path):
    found = {}
    with open(path, encoding="utf-8") as f:
        text = re.sub(r"```.*?```", "", f.read(), flags=re.S)
    for h in re.findall(r"^#+ +(.*?) *$", text, re.M):
        a = re.sub(r"[^\w\- ]", "", re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", h).lower()).replace(" ", "-")
        found[a if a not in found else f"{a}-{found[a]}"] = 1
        found[a] += a in found
    return found


def same(want, got):
    return re.fullmatch(".*".join(map(re.escape, want.split("..."))), got, re.S)


for page in PAGES + NOTES:
    with open(page, encoding="utf-8") as f:
        text = f.read()
    for to in re.findall(r"(?<!`)\]\(([^)\s]+)\)", re.sub(r"```.*?```|`[^`\n]*`", "", text, flags=re.S)):
        if "://" in to:
            continue
        links += 1
        path, _, anchor = to.partition("#")
        path = os.path.normpath(os.path.join(os.path.dirname(page), path)) if path else page
        if not os.path.exists(path):
            fail(page, f"no such file: {to}")
        elif anchor and anchor not in anchors(path):
            fail(page, f"no such heading: {to}")
    if page in NOTES or "-l" in sys.argv:
        continue
    for m in re.finditer(r"(<!-- (raises|fragment) -->\n)?```python\n(.*?)```\n(?:\n```text\n(.*?)```)?", text, re.S):
        how, code, want = m[2], m[3], m[4]
        if how == "fragment" or "NumPy" in code or "import numpy" in code and not __import__("importlib.util").util.find_spec("numpy") or "..." in code:
            continue
        if "import native" not in code:
            code = "from fastpy import native\n" + code
        ran += 1
        with tempfile.NamedTemporaryFile("w", suffix=".py", encoding="utf-8") as f:
            f.write(code)
            f.flush()
            r = subprocess.run([sys.executable, f.name], capture_output=True, text=True, timeout=300, env={**os.environ, "PYTHONPATH": TOP, "FASTPY_VERBOSE": "1"})
        line = text[:m.start()].count("\n") + 1
        raises = how == "raises" or "NotProved" in text[m.end():m.end() + 30]
        if raises:
            if not r.returncode or want and not same("..." + want.strip(), r.stderr.strip()):
                fail(page, f"the example in line {line} should raise {want}: {r.stderr[-400:]}")
        elif r.returncode:
            fail(page, f"the example in line {line} fails: {r.stderr[-400:]}")
        elif want is not None and not same(want.strip(), r.stdout.strip()):
            fail(page, f"the example in line {line} prints {r.stdout!r} instead of {want!r}")
        elif "interpreting" in r.stderr:
            fail(page, f"the example in line {line} is not compiled: {r.stderr[-300:]}")
if "-l" not in sys.argv and ran < 20:
    fail(TOP, f"only {ran} examples")
print(f"test_docs: {'FAILED' if bad else 'ok'}, {ran} examples, {links} links, {len(PAGES)} pages")
sys.exit(bool(bad))
