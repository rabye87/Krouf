"""Deploy helpers for the GitHub workflow.

  python -m bot.deploy_tools webhook-secret   print the webhook secret derived from TELEGRAM_BOT_TOKEN
  python -m bot.deploy_tools connect          point the Telegram bot at the deployed webhook, set its commands
  python -m bot.deploy_tools runpod IMAGE     create/update the RunPod Serverless GPU endpoint for IMAGE
  python -m bot.deploy_tools selftest         render 3 s of the bundled example on the RunPod endpoint
"""
import hashlib
import os
import sys
import time

APP_NAME = "rabye-avatar"
WORKER = "rabye-avatar"  # RunPod endpoint / template name prefix
GPU_POOLS = ["AMPERE_16", "AMPERE_24", "ADA_24"]  # 16-24 GB cards, cheapest first
COMMANDS = [("start", "البداية والشرح"), ("help", "الشرح"), ("reset", "تفسخ التصويرة")]


def webhook_secret(token):
    # Telegram allows 1-256 chars of A-Z a-z 0-9 _ -; derived, so there is no extra secret to manage
    return hashlib.sha256(f"rabye-avatar-webhook:{token}".encode()).hexdigest()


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
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a") as f:
            f.write(f"### ✅ البوت خدّام\n\nافتح البوت في تيليغرام: https://t.me/{me['username']} وابعث /start\n")


def _output(key, value):
    out = os.environ.get("GITHUB_OUTPUT")
    if out:
        with open(out, "a") as f:
            f.write(f"{key}={value}\n")


def runpod_deploy(image):
    """Point the endpoint at `image` (a new template per image, holding the bot token as an env var)."""
    import runpod
    from runpod.api.ctl_commands import run_rest_request

    runpod.api_key = os.environ["RUNPOD_API_KEY"]
    tag = image.rsplit(":", 1)[-1][:12]
    template = runpod.create_template(name=f"{WORKER}-{tag}-{int(time.time())}", image_name=image,
                                      container_disk_in_gb=20, is_serverless=True,
                                      env={"TELEGRAM_BOT_TOKEN": os.environ["TELEGRAM_BOT_TOKEN"]})
    template_id = template["id"]
    settings = {
        "templateId": template_id,
        "gpu": {"pools": GPU_POOLS, "count": 1},
        "workers": {"min": 0, "max": 1, "idleTimeout": 5},  # scale to zero 5 s after the last job
        "scaling": {"type": "QUEUE_DELAY", "queueDelay": 1},
        "timeout": 30 * 60 * 1000,  # ms; a 2-minute voice note renders in a few minutes
        "flashboot": "FLASHBOOT",
    }
    existing = [e for e in runpod.get_endpoints() if str(e.get("name", "")).startswith(WORKER)]
    if existing:
        endpoint = existing[0]
        old_template = endpoint.get("templateId")
        run_rest_request("PATCH", f"/v2/serverless/{endpoint['id']}", json=settings)
        if old_template and old_template != template_id:
            try:  # old templates hold an old copy of the bot token: remove them
                run_rest_request("DELETE", f"/v2/templates/{old_template}")
            except Exception as e:
                print(f"note: could not delete the previous template: {e}")
        endpoint_id = endpoint["id"]
        print(f"updated RunPod endpoint {endpoint_id}")
    else:
        endpoint = run_rest_request("POST", "/v2/serverless", json={"name": WORKER, "type": "QUEUE", **settings})
        endpoint_id = endpoint["id"]
        print(f"created RunPod endpoint {endpoint_id}")
    _output("endpoint_id", endpoint_id)
    return endpoint_id


def selftest(out="selftest.jpg"):
    import base64

    from bot.runpod_client import RunPod

    gpu = RunPod(os.environ["RUNPOD_API_KEY"], os.environ["RUNPOD_ENDPOINT_ID"])
    t0 = time.time()
    job_id = gpu.start({"selftest": True, "seconds": 3})
    st = gpu.wait(job_id, timeout=45 * 60)
    print(f"RunPod self-test: {st.get('status')} in {time.time() - t0:.0f} s (first run includes pulling the image)")
    if st.get("status") != "COMPLETED":
        sys.exit(f"self-test failed: {str(st)[:2000]}")
    res = st["output"]
    print("stats:", res["stats"])
    print("PREVIEW-JPEG-BASE64:" + res["preview"])
    with open(out, "wb") as f:
        f.write(base64.b64decode(res["preview"]))
    if res["stats"].get("backend") != "torch-cuda":
        sys.exit(f"the worker rendered without the GPU: {res['stats']}")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "webhook-secret":
        print(webhook_secret(os.environ["TELEGRAM_BOT_TOKEN"]))
    elif cmd == "connect":
        connect()
    elif cmd == "runpod":
        runpod_deploy(sys.argv[2])
    elif cmd == "selftest":
        selftest()
    else:
        sys.exit(__doc__)
