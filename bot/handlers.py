"""Turns Telegram updates into replies and render jobs. Runs in the small web container (no GPU)."""
import logging
import time

from . import texts
from .render import MAX_AUDIO_SECONDS, MAX_VIDEO_SOURCE_SECONDS
from .telegram import DOWNLOAD_LIMIT

log = logging.getLogger(__name__)

BUSY_TTL = 30 * 60  # a stuck job never blocks the chat for longer than this


class State:
    """get / set / delete over a plain dict or a modal.Dict."""

    def __init__(self, store):
        self.store = store

    def get(self, key, default=None):
        return self.store.get(key, default)

    def set(self, key, value):
        self.store[key] = value

    def claim(self, key, value):
        """Set `key` only if nobody has; returns the value that is now stored (atomic on a modal.Dict)."""
        if hasattr(self.store, "put"):
            self.store.put(key, value, skip_if_exists=True)
        else:
            self.store.setdefault(key, value)
        return self.store.get(key)

    def delete(self, key):
        try:
            self.store.pop(key)
        except KeyError:
            pass


def source_key(chat_id):
    return f"source:{chat_id}"


def busy_key(chat_id):
    return f"busy:{chat_id}"


def _media(msg):
    """("image" | "video" | "audio", file dict) for the media in a message, or (None, None)."""
    if msg.get("photo"):
        return "image", max(msg["photo"], key=lambda p: (p.get("width", 0) * p.get("height", 0), p.get("file_size", 0)))
    for key, kind in (("voice", "audio"), ("audio", "audio"), ("video", "video"), ("video_note", "video")):
        if msg.get(key):
            return kind, msg[key]
    doc = msg.get("document")
    if doc:
        mime = (doc.get("mime_type") or "").lower()
        for prefix, kind in (("image/", "image"), ("audio/", "audio"), ("video/", "video")):
            if mime.startswith(prefix):
                return kind, doc
        if mime in ("application/ogg", "application/octet-stream") and (doc.get("file_name") or "").lower().endswith(
                (".ogg", ".opus", ".m4a", ".mp3", ".wav", ".aac", ".flac")):
            return "audio", doc
    return None, None


def _busy(state, chat_id, job_active, now):
    """True while this chat's last render job is still queued or running (asked to the GPU host when possible)."""
    busy = state.get(busy_key(chat_id))
    if busy is None:
        return False
    since, job_id = (busy.get("since", 0), busy.get("id")) if isinstance(busy, dict) else (busy, None)
    if now() - since >= BUSY_TTL:
        return False
    if job_id and job_active is not None:
        try:
            return bool(job_active(job_id))
        except Exception:  # cannot tell: do not block the user
            log.warning("could not read the status of job %s", job_id, exc_info=True)
            return False
    return True


def handle_update(update, state, tg, start_job, now=time.time, job_active=None):
    """start_job(job) queues a render and may return its id; job_active(id) says whether it is still running."""
    msg = update.get("message")
    if not msg or msg.get("chat", {}).get("type") != "private":
        return
    chat_id = msg["chat"]["id"]
    text = (msg.get("text") or "").strip()
    command = text.split()[0].split("@")[0].lower() if text.startswith("/") else None
    welcome = texts.WELCOME.format(max_audio=MAX_AUDIO_SECONDS, max_video=MAX_VIDEO_SOURCE_SECONDS)

    owner = state.get("owner")
    if owner is None:
        if command != "/start":
            tg.send_message(chat_id, texts.NEED_START)
            return
        owner = state.claim("owner", chat_id)
        if owner != chat_id:  # someone else claimed it a moment earlier
            tg.send_message(chat_id, texts.PRIVATE)
            return
        tg.send_message(chat_id, welcome)
        tg.send_message(chat_id, texts.OWNER_CLAIMED)
        return
    if chat_id != owner:
        tg.send_message(chat_id, texts.PRIVATE)
        return

    if command in ("/start", "/help"):
        tg.send_message(chat_id, welcome)
        return
    if command == "/reset":
        state.delete(source_key(chat_id))
        tg.send_message(chat_id, texts.RESET)
        return

    kind, f = _media(msg)
    if kind is None:
        tg.send_message(chat_id, texts.UNKNOWN)
        return
    if (f.get("file_size") or 0) > DOWNLOAD_LIMIT:
        tg.send_message(chat_id, texts.TOO_BIG)
        return
    item = {"kind": kind, "file_id": f["file_id"], "file_unique_id": f.get("file_unique_id") or f["file_id"],
            "duration": f.get("duration")}

    if kind == "video" and (item["duration"] or 0) > MAX_VIDEO_SOURCE_SECONDS:
        tg.send_message(chat_id, texts.VIDEO_TOO_LONG.format(seconds=item["duration"], max=MAX_VIDEO_SOURCE_SECONDS))
        return
    if kind in ("image", "video"):
        state.set(source_key(chat_id), item)
        tg.send_message(chat_id, texts.SOURCE_OK_IMAGE if kind == "image" else texts.SOURCE_OK_VIDEO,
                        reply_to=msg.get("message_id"))
        return

    # audio
    if (item["duration"] or 0) > MAX_AUDIO_SECONDS:
        tg.send_message(chat_id, texts.AUDIO_TOO_LONG.format(seconds=item["duration"], max=MAX_AUDIO_SECONDS))
        return
    source = state.get(source_key(chat_id))
    if not source:
        tg.send_message(chat_id, texts.NEED_SOURCE)
        return
    if _busy(state, chat_id, job_active, now):
        tg.send_message(chat_id, texts.BUSY)
        return
    started = now()
    state.set(busy_key(chat_id), {"since": started, "id": None})
    job = {"chat_id": chat_id, "source": source, "audio": item, "reply_to": msg.get("message_id")}
    tg.send_message(chat_id, texts.WORKING, reply_to=msg.get("message_id"))
    try:
        job_id = start_job(job)
        state.set(busy_key(chat_id), {"since": started, "id": job_id})
    except Exception:
        log.exception("could not start the render job")
        state.delete(busy_key(chat_id))
        tg.send_message(chat_id, texts.FAILED)
