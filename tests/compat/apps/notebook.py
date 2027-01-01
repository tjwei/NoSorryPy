"""IPython in process; a notebook run by a real Jupyter kernel and converted to HTML and Python."""
import asyncio, json, os, re, sys, tempfile, warnings
warnings.simplefilter("ignore")
os.environ["IPYTHONDIR"] = os.environ["JUPYTER_CONFIG_DIR"] = folder = tempfile.mkdtemp()
os.chdir(folder)
if "fastpy" in sys.modules:                       # the kernel is a process of its own: have it compiled too
    os.makedirs("share/kernels/python3")
    with open("share/kernels/python3/kernel.json", "w") as f:
        json.dump({"argv": [sys.executable, "-m", "fastpy.core", "run", "-m", "ipykernel_launcher", "-f", "{connection_file}"], "display_name": "Python 3", "language": "python"}, f)
    os.environ["JUPYTER_PATH"] = folder + "/share"
import nbformat
from IPython.core.interactiveshell import InteractiveShell
from nbclient import NotebookClient
from nbconvert import HTMLExporter, PythonExporter

sh = InteractiveShell.instance()
sh.colors = "nocolor"
for cell in ("x = [i * i for i in range(10)]\nx", "%who", "import math\nmath.f?", "1/0", "!echo from the shell", "%%writefile _nb_x.txt\nhello", "print(open('_nb_x.txt').read())\nawait __import__('asyncio').sleep(0, 'awaited')", "def f(:"):
    r = sh.run_cell(cell, store_history=True)
    print("->", r.success, repr(r.result)[:80])
from IPython.core.completer import provisionalcompleter
with provisionalcompleter():
    print([c.text for c in sh.Completer.completions("math.fl", 7)][:3])
print(sh.complete("mat")[1][:3])

nb = nbformat.v4.new_notebook(cells=[
    nbformat.v4.new_markdown_cell("# Test $x^2$"),
    nbformat.v4.new_code_cell("import sys\ntotal = 0\nfor i in range(1000):\n    total += i\nprint(total)"),
    nbformat.v4.new_code_cell("import pandas as pd\npd.DataFrame({'a': [1, 2], 'b': [3.5, None]})"),
    nbformat.v4.new_code_cell("import statistics\nprint('compiled kernel' if 'fastpy' in sys.modules else 'plain kernel', file=open('kernel.txt', 'w'))\n{'k': [1, 2, 3]}"),
    nbformat.v4.new_code_cell("raise ValueError('wanted')", metadata={"tags": ["raises-exception"]}),
], metadata={"kernelspec": {"name": "python3", "display_name": "Python 3"}})
NotebookClient(nb, timeout=60, kernel_name="python3").execute()
for c in nb.cells:
    for o in c.get("outputs", ()):
        print(o.output_type, re.sub(r"\x1b\[[0-9;]*m", "", str(o.get("text") or o.get("data") or o.get("evalue"))))
html, _ = HTMLExporter().from_notebook_node(nb)
print(len(re.sub(r"cell-id=[0-9a-f]+", "", html)), "".join(re.findall(r"<h1.*?</h1>|<td>.*?</td>", html, re.S)))
print(PythonExporter().from_notebook_node(nb)[0])
print(open("kernel.txt").read(), file=sys.stderr)
