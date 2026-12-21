"""RunPod Serverless worker: one job = download the photo and voice from Telegram, render, send the video back.

Input: the job dict built by bot/handlers.py, or {"selftest": true, "seconds": 3} to render the bundled example.
"""
import logging
import os
import tempfile

import runpod

from bot.jobs import run_job
from bot.render import AvatarCache, preview_strip_b64, selftest
from bot.telegram import Telegram

logging.basicConfig(level=logging.INFO)
CACHE = AvatarCache(size=3)  # survives between jobs while the worker stays warm


class NoState:
    """The busy flag lives on the bot side, which asks RunPod for the job status instead."""

    def delete(self, key):
        pass


def handler(event):
    job = event.get("input") or {}
    if job.get("selftest"):
        with tempfile.TemporaryDirectory() as tmp:
            out, stats = selftest(tmp, seconds=float(job.get("seconds", 3)))
            return {"stats": stats, "preview": preview_strip_b64(out)}
    stats = run_job(job, Telegram(os.environ["TELEGRAM_BOT_TOKEN"]), NoState(), cache=CACHE)
    return {"stats": stats}


if __name__ == "__main__":
    runpod.serverless.start({"handler": handler})
