"""A Gradio app started for real and used through its own client."""
import os, tempfile
os.environ.update(GRADIO_ANALYTICS_ENABLED="False", HF_HUB_OFFLINE="1", GRADIO_TEMP_DIR=tempfile.mkdtemp())
import gradio as gr
import numpy as np
from gradio_client import Client


def greet(name, times):
    return "、".join([f"hi {name}"] * int(times)), np.arange(6).reshape(2, 3)


def count(n):
    for i in range(int(n)):
        yield i * i


with gr.Blocks(title="t") as demo:
    with gr.Tab("one"):
        a, b = gr.Textbox(label="name"), gr.Slider(1, 9, 3, step=1)
        out, tab = gr.Textbox(), gr.Dataframe()
        gr.Button("go").click(greet, [a, b], [out, tab], api_name="greet")
    with gr.Tab("two"):
        n, m = gr.Number(4), gr.Number()
        gr.Button("count").click(count, n, m, api_name="count")
_, url, _ = demo.launch(prevent_thread_lock=True, quiet=True, server_name="127.0.0.1", ssr_mode=False)
c = Client(url, verbose=False)
print(c.predict("世界", 3, api_name="/greet"))
j = c.submit(5, api_name="/count")
print(j.result(), j.outputs())
print(c.view_api(return_format="dict"))
print(len(demo.get_config_file()["components"]), [d["api_name"] for d in demo.get_config_file()["dependencies"]])
demo.close()
