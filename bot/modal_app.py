"""The bot's front door, on Modal (CPU only, so no payment card is needed).

Telegram posts every message to `webhook`. It answers in a few milliseconds and, for a photo + voice pair, queues a
render job on the RunPod Serverless GPU endpoint (runpod/handler.py), which sends the finished video to Telegram.

Deploy:  modal deploy -m bot.modal_app      (the GitHub workflow .github/workflows/deploy.yml does it)
"""
import logging
import os

import modal

APP_NAME = "rabye-avatar"

app = modal.App(APP_NAME)
bot_secret = modal.Secret.from_name("rabye-telegram")  # TELEGRAM_BOT_TOKEN, WEBHOOK_SECRET, RUNPOD_API_KEY, RUNPOD_ENDPOINT_ID
state_dict = modal.Dict.from_name("rabye-avatar-state", create_if_missing=True)  # last photo, busy flag
data_volume = modal.Volume.from_name("rabye-avatar-data", create_if_missing=True)  # the owner (never expires)
OWNER_FILE = "/data/owner.txt"

web_image = (
    modal.Image.debian_slim(python_version="3.11")
    .pip_install("fastapi[standard]", "requests")
    .add_local_python_source("bot")
)


@app.function(image=web_image, secrets=[bot_secret], volumes={"/data": data_volume}, scaledown_window=120, timeout=60)
@modal.asgi_app()
def webhook():
    from bot.runpod_client import RunPod
    from bot.state import OwnerOnVolume
    from bot.telegram import Telegram
    from bot.web import create_api

    logging.basicConfig(level=logging.INFO)
    gpu = RunPod(os.environ["RUNPOD_API_KEY"], os.environ["RUNPOD_ENDPOINT_ID"])
    return create_api(Telegram(os.environ["TELEGRAM_BOT_TOKEN"]), OwnerOnVolume(state_dict, data_volume, OWNER_FILE),
                      start_job=gpu.start, secret=os.environ["WEBHOOK_SECRET"], job_active=gpu.active)
