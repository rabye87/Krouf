"""Deploy helpers for the GitHub workflow.

  python -m bot.deploy_tools webhook-secret   print the webhook secret derived from TELEGRAM_BOT_TOKEN
  python -m bot.deploy_tools space            create/update the owner's ZeroGPU Space and wait until it runs
  python -m bot.deploy_tools connect          point the Telegram bot at the deployed webhook, set its commands
  python -m bot.deploy_tools selftest         render 2 s of a sample face through the Space (uses ~30 s of quota)
"""
import hashlib
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

APP_NAME = "rabye-avatar"
SPACE_NAME = "krouf-avatar"
ROOT = Path(__file__).resolve().parent.parent
COMMANDS = [("start", "البداية والشرح"), ("help", "الشرح"), ("reset", "تفسخ التصويرة")]
SAMPLES = "https://raw.githubusercontent.com/Ampixa/talkinghead/887c7fc0581cd58ec68ab5f3951722befa861109/examples"


def webhook_secret(token):
    # Telegram allows 1-256 chars of A-Z a-z 0-9 _ -; derived, so there is no extra secret to manage
    return hashlib.sha256(f"rabye-avatar-webhook:{token}".encode()).hexdigest()


def _output(key, value):
    out = os.environ.get("GITHUB_OUTPUT")
    if out:
        with open(out, "a") as f:
            f.write(f"{key}={value}\n")


def _summary(text):
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if path:
        with open(path, "a") as f:
            f.write(text + "\n")


def space():
    from huggingface_hub import HfApi
    from huggingface_hub.utils import HfHubHTTPError

    api = HfApi(token=os.environ["HF_TOKEN"])
    user = api.whoami()["name"]
    space_id = f"{user}/{SPACE_NAME}"
    try:
        api.create_repo(space_id, repo_type="space", space_sdk="gradio", space_hardware="zero-a10g", exist_ok=True)
    except HfHubHTTPError as e:
        _summary("### ⚠️ Hugging Face رفض يعمل ZeroGPU Space\n\nالحساب المجاني ينجم يعمل ZeroGPU Space كان كي يكون "
                 "**الإيميل مأكّد** و**عمر الحساب أكثر من 30 يوم**. الخطأ:\n\n```\n" + str(e)[:800] + "\n```")
        raise
    with tempfile.TemporaryDirectory() as tmp:  # the Space = hf_space/ + the shared render code
        stage = Path(tmp)
        shutil.copytree(ROOT / "hf_space", stage, dirs_exist_ok=True)
        (stage / "bot").mkdir()
        for f in ("__init__.py", "render.py"):
            shutil.copy2(ROOT / "bot" / f, stage / "bot" / f)
        api.upload_folder(repo_id=space_id, repo_type="space", folder_path=str(stage),
                          commit_message=f"Deploy from GitHub {os.environ.get('GITHUB_SHA', '')[:7]}",
                          ignore_patterns=["__pycache__/*", "*.pyc"])
    runtime = api.get_space_runtime(space_id)
    if "zero" not in str(runtime.hardware or "") and "zero" not in str(runtime.requested_hardware or ""):
        api.request_space_hardware(space_id, "zero-a10g")
    print(f"Space https://huggingface.co/spaces/{space_id} - waiting for it to build and start")
    end, stage = time.time() + 45 * 60, None
    while time.time() < end:
        stage = api.get_space_runtime(space_id).stage
        if stage == "RUNNING":
            break
        if stage in ("BUILD_ERROR", "RUNTIME_ERROR", "CONFIG_ERROR", "NO_APP_FILE"):
            sys.exit(f"Space failed: {stage}. Logs: https://huggingface.co/spaces/{space_id}?logs=container")
        time.sleep(20)
    else:
        sys.exit(f"Space not running after 45 min (last stage {stage})")
    print(f"Space running: {space_id} on {api.get_space_runtime(space_id).hardware}")
    _output("space_id", space_id)
    return space_id


def connect():
    import modal

    from bot.telegram import Telegram

    token = os.environ["TELEGRAM_BOT_TOKEN"]
    url = modal.Function.from_name(APP_NAME, "webhook").get_web_url()
    if not url:
        sys.exit("the deployed app has no webhook URL")
    tg = Telegram(token)
    tg.set_webhook(url.rstrip("/") + "/", webhook_secret(token))
    tg.set_commands(COMMANDS)
    me = tg.me()
    print(f"webhook: {url}")
    print(f"bot: https://t.me/{me['username']}")
    _summary(f"### ✅ البوت خدّام\n\nافتح البوت في تيليغرام: https://t.me/{me['username']} وابعث /start\n")


def selftest(out="selftest.jpg"):
    import base64
    import subprocess

    import requests

    from bot.render import preview_strip_b64
    from bot.space_client import SpaceRenderer

    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        face, speech, clip = tmp / "face.jpg", tmp / "speech.wav", tmp / "clip.wav"
        face.write_bytes(requests.get(f"{SAMPLES}/faces/face15.jpg", timeout=60).content)
        speech.write_bytes(requests.get(f"{SAMPLES}/audio/english_male_2.wav", timeout=60).content)
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(speech), "-t", "2", str(clip)], check=True)
        t0 = time.time()
        renderer = SpaceRenderer(os.environ["SPACE_ID"], os.environ["HF_TOKEN"])
        stats = renderer(face, "image", clip, tmp / "out.mp4", tmp)
        print(f"Space self-test: {stats} (round trip {time.time() - t0:.0f} s)")
        b64 = preview_strip_b64(tmp / "out.mp4")
        print("PREVIEW-JPEG-BASE64:" + b64)
        Path(out).write_bytes(base64.b64decode(b64))
    if stats.get("backend") != "torch-cuda":
        sys.exit(f"the Space rendered without the GPU: {stats}")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "webhook-secret":
        print(webhook_secret(os.environ["TELEGRAM_BOT_TOKEN"]))
    elif cmd == "space":
        space()
    elif cmd == "connect":
        connect()
    elif cmd == "selftest":
        selftest()
    else:
        sys.exit(__doc__)
