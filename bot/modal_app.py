"""The server, on Modal (serverless: billed per second, idle = free).

  webhook   small CPU container: Telegram calls it for every message; it answers fast and queues render jobs.
  Renderer  one T4 GPU container: downloads the photo and voice from Telegram, renders, sends the video back.
            It starts on the first job and shuts down 30 s after the last one (idle GPU time costs credits).

Deploy:  modal deploy -m bot.modal_app      (the GitHub workflow .github/workflows/deploy.yml does it)
"""
import logging
import os
from pathlib import Path

import modal

APP_NAME = "rabye-avatar"
# ampixa-talkinghead at the revision its README pins as reviewed (Apache-2.0)
AMPIXA = "git+https://github.com/Ampixa/talkinghead.git@887c7fc0581cd58ec68ab5f3951722befa861109"
WEIGHTS = "/root/.cache/ampixa_talkinghead/weights"

app = modal.App(APP_NAME)
telegram_secret = modal.Secret.from_name("rabye-telegram")  # TELEGRAM_BOT_TOKEN, WEBHOOK_SECRET
state_dict = modal.Dict.from_name("rabye-avatar-state", create_if_missing=True)  # last photo, busy flag
data_volume = modal.Volume.from_name("rabye-avatar-data", create_if_missing=True)  # the owner (never expires)
OWNER_FILE = "/data/owner.txt"


gpu_image = (
    modal.Image.debian_slim(python_version="3.11")
    .apt_install("git", "ffmpeg", "libgl1", "libegl1", "libgles2", "libglib2.0-0")  # MediaPipe needs EGL/GLES
    .pip_install("torch==2.5.1", index_url="https://download.pytorch.org/whl/cu121")
    .pip_install(f"ampixa-talkinghead[torch] @ {AMPIXA}", "requests")
    .add_local_file(Path(__file__).with_name("warmup.py"), "/opt/warmup.py", copy=True)
    .run_commands("python /opt/warmup.py", gpu="T4")
    .env({"AMPIXA_TH_WEIGHTS": WEIGHTS, "HF_HUB_OFFLINE": "1"})  # weights are in the image: no network at render
    .add_local_python_source("bot")
)

web_image = (
    modal.Image.debian_slim(python_version="3.11")
    .pip_install("fastapi[standard]", "requests")
    .add_local_python_source("bot")
)


@app.cls(image=gpu_image, gpu="T4", secrets=[telegram_secret], timeout=1800, scaledown_window=30, max_containers=1)
class Renderer:
    @modal.enter()
    def load(self):
        logging.basicConfig(level=logging.INFO)
        import ampixa_talkinghead  # noqa: F401  (imports torch & friends once per container)

        from bot.render import AvatarCache
        self.cache = AvatarCache(size=3)

    @modal.method()
    def run_job(self, job):
        from bot.handlers import State
        from bot.jobs import run_job
        from bot.telegram import Telegram
        return run_job(job, Telegram(os.environ["TELEGRAM_BOT_TOKEN"]), State(state_dict), cache=self.cache)

    @modal.method()
    def selftest(self, seconds: float = 3.0):
        import tempfile

        from bot.render import selftest
        with tempfile.TemporaryDirectory() as tmp:
            out, stats = selftest(tmp, seconds=seconds)
            return {"stats": stats, "mp4": out.read_bytes()}


@app.function(image=web_image, secrets=[telegram_secret], volumes={"/data": data_volume}, scaledown_window=120,
              timeout=60)
@modal.asgi_app()
def webhook():
    from bot.state import OwnerOnVolume
    from bot.telegram import Telegram
    from bot.web import create_api

    logging.basicConfig(level=logging.INFO)
    return create_api(Telegram(os.environ["TELEGRAM_BOT_TOKEN"]), OwnerOnVolume(state_dict, data_volume, OWNER_FILE),
                      start_job=lambda job: Renderer().run_job.spawn(job), secret=os.environ["WEBHOOK_SECRET"])
