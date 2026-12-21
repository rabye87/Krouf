"""Deploy helpers for the GitHub workflow.

  python -m bot.deploy_tools webhook-secret   print the webhook secret derived from TELEGRAM_BOT_TOKEN
  python -m bot.deploy_tools connect          point the Telegram bot at the deployed webhook, set its commands
  python -m bot.deploy_tools selftest OUT.mp4 render the bundled example on the deployed GPU and save it
"""
import hashlib
import os
import sys
import time

APP_NAME = "rabye-avatar"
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


def selftest(out):
    import modal

    renderer = modal.Cls.from_name(APP_NAME, "Renderer")()
    t0 = time.time()
    res = renderer.selftest.remote(3.0)
    with open(out, "wb") as f:
        f.write(res["mp4"])
    print(f"GPU self-test: {res['stats']} (round trip incl. cold start {time.time() - t0:.0f} s) -> {out}")
    from bot.render import preview_strip_b64
    print("PREVIEW-JPEG-BASE64:" + preview_strip_b64(out))


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "webhook-secret":
        print(webhook_secret(os.environ["TELEGRAM_BOT_TOKEN"]))
    elif cmd == "connect":
        connect()
    elif cmd == "selftest":
        selftest(sys.argv[2] if len(sys.argv) > 2 else "selftest.mp4")
    else:
        sys.exit(__doc__)
