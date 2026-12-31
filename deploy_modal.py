"""Puts wrongcite online with Modal. Run: modal deploy deploy_modal.py

Two parts, and both shut down when nobody is using them:
  web    the site, the queue and the paper lookups, on a cheap CPU container
  Model  the language model on a small GPU, started only for the model checks
"""
import os
import subprocess
import time
import urllib.request
from pathlib import Path

import modal

MODEL = "qwen3.5:4b"  # the model the accuracy test used
OLLAMA_VERSION = "0.40.26"
HERE = Path(__file__).parent

app = modal.App("wrongcite")
volume = modal.Volume.from_name("wrongcite-data", create_if_missing=True)

# Both are optional. Set them on your computer before deploying to use them.
optional = modal.Secret.from_dict({
    name: os.environ[name]
    for name in ("WRONGCITE_CONTACT_EMAIL", "WRONGCITE_OPENALEX_KEY") if name in os.environ
})

model_image = (
    modal.Image.debian_slim(python_version="3.13")
    .apt_install("curl", "ca-certificates", "zstd")
    .env({"OLLAMA_MODELS": "/models", "OLLAMA_NUM_PARALLEL": "1"})
    .run_commands(
        f"curl -fsSL https://ollama.com/install.sh | OLLAMA_VERSION={OLLAMA_VERSION} sh",
        # The model is part of the image, so a cold start doesn't download it.
        f"ollama serve & until ollama list >/dev/null 2>&1; do sleep 1; done; ollama pull {MODEL}",
    )
    .uv_pip_install("httpx==0.29.0")
)

web_image = (
    modal.Image.debian_slim(python_version="3.13")
    .uv_pip_install(
        "fastapi==0.170.8", "httpx==0.29.0", "langgraph==1.3.6",
        "langgraph-checkpoint-sqlite==3.2.0", "pymupdf==2.3",
        "python-multipart==0.0.36", "uvicorn==0.55.0",
    )
    .env({
        "WRONGCITE_DATA_DIR": "/tmp/wrongcite",
        "WRONGCITE_MODEL": MODEL,
        "WRONGCITE_MAX_PER_VISITOR": "5",
        "WRONGCITE_MAX_PER_DAY": "30",
    })
    .add_local_dir(HERE / "src" / "wrongcite", "/root/wrongcite", ignore=["**/__pycache__"])
)


@app.cls(image=model_image, gpu="T4", memory=6144, max_containers=1,
         scaledown_window=60, timeout=120, startup_timeout=300)
@modal.concurrent(max_inputs=8)
class Model:
    @modal.enter()
    def start(self):
        import httpx
        subprocess.Popen(["ollama", "serve"])
        self.client = httpx.Client(base_url="http://127.0.0.1:11434", timeout=110, trust_env=False)
        for _ in range(60):
            try:
                self.client.get("/api/version")
                break
            except httpx.HTTPError:
                time.sleep(0.5)

    @modal.method()
    def chat(self, body: dict) -> tuple[int, dict]:
        response = self.client.post("/api/chat", json=body)
        return response.status_code, response.json()


class RemoteModel:
    """Stands in for the Ollama client that Judge uses, and calls the GPU instead."""

    def post(self, path: str, json: dict):
        import httpx
        try:
            status, body = Model().chat.remote(json)
        except Exception as e:  # reported as "the model isn't responding", and can be continued
            print(f"model call failed: {e!r}")
            raise httpx.ConnectError("The GPU call failed.") from e
        return httpx.Response(status, json=body)


# One web container at most, because the queue lives inside it.
@app.function(image=web_image, volumes={"/backup": volume}, secrets=[optional],
              cpu=0.5, memory=1024, max_containers=1, scaledown_window=600)
@modal.concurrent(max_inputs=100)
@modal.asgi_app()
def web():
    from wrongcite import config
    from wrongcite.app import create_app
    from wrongcite.backup import Backup
    from wrongcite.judge import Judge

    backup = Backup(config.DATA_DIR, Path("/backup"), volume.commit)
    return create_app(judge=Judge(RemoteModel()), backup=backup)


# Wakes the site so results older than a day get deleted even with no visitors,
# and so a check that was interrupted gets finished.
@app.function(schedule=modal.Cron("0 */8 * * *"))
def tidy():
    urllib.request.urlopen(web.get_web_url() + "/api/limits", timeout=120).read()
