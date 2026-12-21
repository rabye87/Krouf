"""One render job: download the photo and voice from Telegram, render, send the video back."""
import logging
import tempfile
import time
from pathlib import Path

from . import render, texts
from .space_client import GpuBusyError, QuotaError
from .handlers import busy_key

log = logging.getLogger(__name__)


def run_job(job, tg, state, cache=None, render_fn=render.render, fit_fn=render.fit_for_telegram):
    chat_id = job["chat_id"]
    source, audio = job["source"], job["audio"]
    t0 = time.time()
    try:
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            tg.send_chat_action(chat_id, "record_video")
            src = tg.download(source["file_id"], tmp / "source")
            aud = tg.download(audio["file_id"], tmp / "audio")
            out = tmp / "avatar.mp4"
            stats = render_fn(src, source["kind"], aud, out, tmp, cache=cache, key=source.get("file_unique_id"))
            stats["took"] = round(time.time() - t0)  # what the user waited, wake-up and queue included
            tg.send_chat_action(chat_id, "upload_video")
            tg.send_video(chat_id, fit_fn(out), caption=texts.DONE.format(seconds=stats["seconds"], took=stats["took"]),
                          width=stats.get("width"), height=stats.get("height"), duration=stats["seconds"],
                          reply_to=job.get("reply_to"))
            log.info("job done for chat %s: %s", chat_id, stats)
            return stats
    except QuotaError:
        tg.send_message(chat_id, texts.QUOTA)
    except GpuBusyError:
        tg.send_message(chat_id, texts.GPU_BUSY)
    except render.TooLongError as e:
        tg.send_message(chat_id, texts.AUDIO_TOO_LONG.format(seconds=round(e.seconds), max=e.limit))
    except render.NoFaceError as e:
        log.info("no face: %s", e)
        tg.send_message(chat_id, texts.NO_FACE)
    except render.BadInputError as e:
        log.info("bad input: %s", e)
        tg.send_message(chat_id, texts.BAD_INPUT)
    except Exception:
        log.exception("job failed for chat %s", chat_id)
        try:
            tg.send_message(chat_id, texts.FAILED)
        except Exception:
            log.exception("could not report the failure")
    finally:
        state.delete(busy_key(chat_id))
    return None
