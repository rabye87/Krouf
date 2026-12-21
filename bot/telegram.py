"""A small Telegram Bot API client (only the calls the bot uses)."""
import logging
from pathlib import Path

import requests

log = logging.getLogger(__name__)

API = "https://api.telegram.org"
DOWNLOAD_LIMIT = 20 * 1024 * 1024  # the Bot API refuses getFile above 20 MB
UPLOAD_LIMIT = 50 * 1024 * 1024  # and uploads above 50 MB


class TelegramError(RuntimeError):
    pass


class Telegram:
    def __init__(self, token, session=None, timeout=60):
        if not token:
            raise ValueError("missing Telegram bot token")
        self.token = token
        self.http = session or requests.Session()
        self.timeout = timeout

    def call(self, method, data=None, files=None, timeout=None):
        r = self.http.post(f"{API}/bot{self.token}/{method}", data=data, files=files, timeout=timeout or self.timeout)
        try:
            body = r.json()
        except ValueError:
            raise TelegramError(f"{method}: HTTP {r.status_code}, not JSON") from None
        if not body.get("ok"):
            raise TelegramError(f"{method}: {body.get('error_code')} {body.get('description')}")
        return body["result"]

    def send_message(self, chat_id, text, reply_to=None):
        data = {"chat_id": chat_id, "text": text}
        if reply_to:
            data["reply_parameters"] = f'{{"message_id": {int(reply_to)}, "allow_sending_without_reply": true}}'
        return self.call("sendMessage", data)

    def send_chat_action(self, chat_id, action):
        try:
            self.call("sendChatAction", {"chat_id": chat_id, "action": action}, timeout=15)
        except (TelegramError, requests.RequestException) as e:  # cosmetic only
            log.warning("sendChatAction failed: %s", e)

    def download(self, file_id, dest):
        """Download a file sent to the bot into `dest` (a path); returns the path."""
        info = self.call("getFile", {"file_id": file_id})
        size = info.get("file_size") or 0
        if size > DOWNLOAD_LIMIT:
            raise TelegramError(f"file is {size} bytes, above the Bot API's 20 MB download limit")
        dest = Path(dest)
        url = f"{API}/file/bot{self.token}/{info['file_path']}"
        with self.http.get(url, stream=True, timeout=self.timeout) as r:
            if r.status_code != 200:
                raise TelegramError(f"download: HTTP {r.status_code}")
            with open(dest, "wb") as f:
                for chunk in r.iter_content(1 << 16):
                    f.write(chunk)
        return dest

    def send_video(self, chat_id, path, caption=None, width=None, height=None, duration=None, reply_to=None):
        data = {"chat_id": chat_id, "supports_streaming": "true"}
        for k, v in (("caption", caption), ("width", width), ("height", height), ("duration", duration)):
            if v:
                data[k] = v if isinstance(v, str) else str(int(round(v)))
        if reply_to:
            data["reply_parameters"] = f'{{"message_id": {int(reply_to)}, "allow_sending_without_reply": true}}'
        with open(path, "rb") as f:
            return self.call("sendVideo", data, files={"video": ("avatar.mp4", f, "video/mp4")}, timeout=300)

    def set_webhook(self, url, secret_token):
        return self.call("setWebhook", {"url": url, "secret_token": secret_token, "allowed_updates": '["message"]',
                                        "drop_pending_updates": "true", "max_connections": "10"})

    def set_commands(self, commands):
        import json
        return self.call("setMyCommands", {"commands": json.dumps([{"command": c, "description": d} for c, d in commands],
                                                                  ensure_ascii=False)})

    def me(self):
        return self.call("getMe")
