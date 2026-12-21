"""The bot's always-on part, on Modal (CPU only: free, no payment card needed).

  webhook  Telegram posts every message here; it answers in milliseconds and, for a photo + voice pair, starts `deliver`.
  deliver  downloads the photo and voice from Telegram, has the owner's Hugging Face ZeroGPU Space (hf_space/app.py)
           render the video with the owner's free daily GPU quota, and sends the video back to Telegram.

Deploy:  modal deploy -m bot.modal_app      (the GitHub workflow .github/workflows/deploy.yml does it)
"""
import logging
import os

import modal

APP_NAME = "rabye-avatar"

app = modal.App(APP_NAME)
bot_secret = modal.Secret.from_name("rabye-telegram")  # TELEGRAM_BOT_TOKEN, WEBHOOK_SECRET, HF_TOKEN, SPACE_ID
state_dict = modal.Dict.from_name("rabye-avatar-state", create_if_missing=True)  # last photo, busy flag
data_volume = modal.Volume.from_name("rabye-avatar-data", create_if_missing=True)  # the owner (never expires)
OWNER_FILE = "/data/owner.txt"

image = (
    modal.Image.debian_slim(python_version="3.11")
    .apt_install("ffmpeg")
    .pip_install("fastapi[standard]", "requests", "gradio_client==2.7.2", "huggingface_hub==2.8.0")
    .add_local_python_source("bot")
)


@app.function(image=image, secrets=[bot_secret], timeout=1200, max_containers=2)
def deliver(job):
    from bot import texts
    from bot.handlers import State
    from bot.jobs import run_job
    from bot.space_client import SpaceRenderer
    from bot.telegram import Telegram

    logging.basicConfig(level=logging.INFO)
    tg = Telegram(os.environ["TELEGRAM_BOT_TOKEN"])
    space = SpaceRenderer(os.environ["SPACE_ID"], os.environ["HF_TOKEN"],
                          on_wake=lambda: tg.send_message(job["chat_id"], texts.WAKING))
    return run_job(job, tg, State(state_dict), render_fn=space)


@app.function(image=image, secrets=[bot_secret], volumes={"/data": data_volume}, scaledown_window=120, timeout=60)
@modal.asgi_app()
def webhook():
    from bot.state import OwnerOnVolume
    from bot.telegram import Telegram
    from bot.web import create_api

    logging.basicConfig(level=logging.INFO)
    return create_api(Telegram(os.environ["TELEGRAM_BOT_TOKEN"]), OwnerOnVolume(state_dict, data_volume, OWNER_FILE),
                      start_job=lambda job: deliver.spawn(job).object_id, secret=os.environ["WEBHOOK_SECRET"])
