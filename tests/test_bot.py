"""Bot logic with a fake Telegram and a dict for state (no network, no GPU)."""
import shutil
import subprocess
from pathlib import Path

import pytest

from bot import handlers, jobs, render, texts
from bot.handlers import State, busy_key, handle_update, source_key

OWNER, STRANGER = 111, 222


class FakeTelegram:
    def __init__(self, files=None):
        self.sent, self.videos, self.actions = [], [], []
        self.files = files or {}

    def send_message(self, chat_id, text, reply_to=None):
        self.sent.append((chat_id, text))

    def send_chat_action(self, chat_id, action):
        self.actions.append(action)

    def download(self, file_id, dest):
        Path(dest).write_bytes(self.files.get(file_id, b"x"))
        return Path(dest)

    def send_video(self, chat_id, path, caption=None, **kw):
        self.videos.append((chat_id, Path(path).name, caption))

    def texts_to(self, chat_id):
        return [t for c, t in self.sent if c == chat_id]


def msg(chat_id, mid=1, **fields):
    return {"update_id": mid, "message": {"message_id": mid, "chat": {"id": chat_id, "type": "private"}, **fields}}


PHOTO = {"photo": [{"file_id": "small", "file_unique_id": "s", "width": 90, "height": 90},
                   {"file_id": "big", "file_unique_id": "b", "width": 1280, "height": 960}]}
VOICE = {"voice": {"file_id": "v1", "file_unique_id": "uv1", "duration": 7, "mime_type": "audio/ogg"}}


@pytest.fixture
def bot():
    tg, store, jobs_started = FakeTelegram(), {}, []
    clock = [1000.0]

    def send(update):
        handle_update(update, State(store), tg, start_job=jobs_started.append, now=lambda: clock[0])

    send(msg(OWNER, text="/start"))
    return tg, store, jobs_started, send, clock


def test_first_start_claims_the_bot(bot):
    tg, store, _, send, _ = bot
    assert store["owner"] == OWNER
    assert texts.OWNER_CLAIMED in tg.texts_to(OWNER)
    send(msg(STRANGER, text="/start"))
    assert tg.texts_to(STRANGER) == [texts.PRIVATE]


def test_nothing_before_start():
    tg, store = FakeTelegram(), {}
    handle_update(msg(OWNER, **VOICE), State(store), tg, start_job=lambda j: None)
    assert tg.texts_to(OWNER) == [texts.NEED_START] and "owner" not in store


def test_photo_then_voice_starts_one_job(bot):
    tg, store, started, send, _ = bot
    send(msg(OWNER, 2, **PHOTO))
    assert store[source_key(OWNER)]["file_id"] == "big"  # the largest size
    send(msg(OWNER, 3, **VOICE))
    assert len(started) == 1
    job = started[0]
    assert job["source"]["kind"] == "image" and job["audio"]["file_id"] == "v1" and job["reply_to"] == 3
    assert busy_key(OWNER) in store and tg.texts_to(OWNER)[-1] == texts.WORKING


def test_voice_without_photo(bot):
    tg, _, started, send, _ = bot
    send(msg(OWNER, 2, **VOICE))
    assert started == [] and tg.texts_to(OWNER)[-1] == texts.NEED_SOURCE


def test_busy_until_done_or_expired(bot):
    tg, store, started, send, clock = bot
    send(msg(OWNER, 2, **PHOTO))
    send(msg(OWNER, 3, **VOICE))
    send(msg(OWNER, 4, **VOICE))
    assert len(started) == 1 and tg.texts_to(OWNER)[-1] == texts.BUSY
    clock[0] += handlers.BUSY_TTL + 1  # a job that never reported back stops blocking
    send(msg(OWNER, 5, **VOICE))
    assert len(started) == 2


def test_limits(bot):
    tg, _, started, send, _ = bot
    send(msg(OWNER, 2, **PHOTO))
    send(msg(OWNER, 3, voice={"file_id": "v", "duration": render.MAX_AUDIO_SECONDS + 5}))
    assert "طويل" in tg.texts_to(OWNER)[-1]
    send(msg(OWNER, 4, audio={"file_id": "a", "file_size": 30 * 1024 * 1024, "duration": 5}))
    assert tg.texts_to(OWNER)[-1] == texts.TOO_BIG
    send(msg(OWNER, 5, video={"file_id": "vid", "duration": render.MAX_VIDEO_SOURCE_SECONDS + 1}))
    assert "طويل" in tg.texts_to(OWNER)[-1]
    assert started == []


def test_documents_and_video_sources(bot):
    tg, store, started, send, _ = bot
    send(msg(OWNER, 2, document={"file_id": "d", "file_unique_id": "ud", "mime_type": "image/png"}))
    assert store[source_key(OWNER)]["kind"] == "image"
    send(msg(OWNER, 3, video_note={"file_id": "n", "file_unique_id": "un", "duration": 8}))
    assert store[source_key(OWNER)]["kind"] == "video" and tg.texts_to(OWNER)[-1] == texts.SOURCE_OK_VIDEO
    send(msg(OWNER, 4, document={"file_id": "m", "mime_type": "application/octet-stream", "file_name": "a.m4a"}))
    assert started and started[-1]["audio"]["file_id"] == "m"


def test_reset_and_help(bot):
    tg, store, _, send, _ = bot
    send(msg(OWNER, 2, **PHOTO))
    send(msg(OWNER, 3, text="/reset"))
    assert source_key(OWNER) not in store and tg.texts_to(OWNER)[-1] == texts.RESET
    send(msg(OWNER, 4, text="/help@SomeBot"))
    assert "تصويرة" in tg.texts_to(OWNER)[-1]
    send(msg(OWNER, 5, text="salam"))
    assert tg.texts_to(OWNER)[-1] == texts.UNKNOWN


def test_groups_are_ignored(bot):
    tg, _, _, send, _ = bot
    n = len(tg.sent)
    send({"message": {"message_id": 9, "chat": {"id": -5, "type": "group"}, "text": "/start"}})
    assert len(tg.sent) == n


def _job():
    return {"chat_id": OWNER, "source": {"kind": "image", "file_id": "p", "file_unique_id": "up"},
            "audio": {"file_id": "a"}, "reply_to": 3}


@pytest.mark.parametrize("error, reply", [
    (render.NoFaceError("no usable frontal face"), texts.NO_FACE),
    (render.BadInputError("cannot decode"), texts.BAD_INPUT),
    (RuntimeError("cuda died"), texts.FAILED),
])
def test_job_errors_are_reported_and_clear_busy(error, reply):
    tg, store = FakeTelegram(), {busy_key(OWNER): 1.0}

    def boom(*a, **k):
        raise error

    jobs.run_job(_job(), tg, State(store), render_fn=boom)
    assert tg.texts_to(OWNER) == [reply] and busy_key(OWNER) not in store


def test_job_too_long_after_decoding():
    tg, store = FakeTelegram(), {busy_key(OWNER): 1.0}

    def long(*a, **k):
        raise render.TooLongError(300, 120)

    jobs.run_job(_job(), tg, State(store), render_fn=long)
    assert "300" in tg.texts_to(OWNER)[0] and busy_key(OWNER) not in store


def test_job_sends_the_video():
    tg, store = FakeTelegram(), {busy_key(OWNER): 1.0}

    def fake_render(src, kind, aud, out, tmp, cache=None, key=None):
        Path(out).write_bytes(b"mp4")
        assert kind == "image" and key == "up"
        return {"seconds": 7.0, "took": 42.0, "width": 720, "height": 960}

    stats = jobs.run_job(_job(), tg, State(store), render_fn=fake_render, fit_fn=lambda p: p)
    assert stats["seconds"] == 7.0 and tg.videos and "7.0" in tg.videos[0][2] and busy_key(OWNER) not in store


def test_avatar_cache_keeps_the_newest():
    c = render.AvatarCache(size=2)
    c.put("a", 1), c.put("b", 2)
    assert c.get("a") == 1  # "a" is now the newest
    c.put("c", 3)
    assert c.get("b") is None and c.get("a") == 1 and c.get("c") == 3


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")
def test_media_helpers(tmp_path):
    src = tmp_path / "voice.ogg"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "sine=frequency=220:duration=2.5",
                    "-c:a", "libopus", str(src)], check=True)
    assert abs(render.prepare_audio(src, tmp_path / "s.wav") - 2.5) < 0.1
    with pytest.raises(render.BadInputError):
        render.prepare_audio(tmp_path / "s.wav.missing", tmp_path / "x.wav")
    vid = tmp_path / "v.mp4"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=size=640x480:rate=30:duration=3",
                    "-pix_fmt", "yuv420p", str(vid)], check=True)
    out = render.prepare_video_source(vid, tmp_path / "v25.mp4")
    info = render.probe(out)
    assert info["width"] == 640 and not info["has_audio"] and abs(info["duration"] - 3) < 0.1
    assert render.fit_for_telegram(out) == out  # small files go as they are
    smaller = render.fit_for_telegram(out, limit=1000)
    assert smaller != out and smaller.exists()


def test_webhook_checks_the_secret_and_never_fails():
    from fastapi.testclient import TestClient

    from bot.web import create_api
    tg, store, started = FakeTelegram(), {}, []
    client = TestClient(create_api(tg, State(store), started.append, secret="s3cret"))
    assert client.get("/").json() == {"ok": True}
    assert client.post("/", json=msg(OWNER, text="/start")).status_code == 403
    assert client.post("/", json=msg(OWNER, text="/start"), headers={"X-Telegram-Bot-Api-Secret-Token": "nope"}).status_code == 403
    ok = {"X-Telegram-Bot-Api-Secret-Token": "s3cret"}
    assert client.post("/", json=msg(OWNER, text="/start"), headers=ok).json() == {"ok": True}
    assert store["owner"] == OWNER
    tg.send_message = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("telegram down"))
    assert client.post("/", json=msg(OWNER, 2, text="/help"), headers=ok).status_code == 200


def test_job_that_cannot_start_is_reported(bot):
    tg, store, _, _, clock = bot

    def broken(job):
        raise RuntimeError("modal down")

    handle_update(msg(OWNER, 2, **PHOTO), State(store), tg, start_job=broken)
    handle_update(msg(OWNER, 3, **VOICE), State(store), tg, start_job=broken, now=lambda: clock[0])
    assert tg.texts_to(OWNER)[-1] == texts.FAILED and busy_key(OWNER) not in store


class FakeVolume:
    def __init__(self):
        self.commits = self.reloads = 0

    def commit(self):
        self.commits += 1

    def reload(self):
        self.reloads += 1


def test_owner_survives_on_the_volume(tmp_path):
    from bot.state import OwnerOnVolume
    vol, path = FakeVolume(), tmp_path / "data" / "owner.txt"
    tg, store = FakeTelegram(), {}
    state = OwnerOnVolume(store, vol, path)
    handle_update(msg(OWNER, text="/start"), state, tg, start_job=lambda j: None)
    assert path.read_text() == str(OWNER) and vol.commits == 1 and "owner" not in store
    # a fresh container (empty dict, e.g. after the 7-day Dict expiry) still knows the owner
    state2 = OwnerOnVolume({}, FakeVolume(), path)
    handle_update(msg(STRANGER, text="/start"), state2, tg, start_job=lambda j: None)
    assert tg.texts_to(STRANGER) == [texts.PRIVATE] and state2.get("owner") == OWNER
    state2.set(source_key(OWNER), {"x": 1})
    assert state2.get(source_key(OWNER)) == {"x": 1}


def test_busy_follows_the_gpu_job_status(bot):
    tg, store, started, send, clock = bot
    status = {"active": True}

    def start(job):
        started.append(job)
        return f"job-{len(started)}"

    def go(mid):
        handle_update(msg(OWNER, mid, **VOICE), State(store), tg, start_job=start, now=lambda: clock[0],
                      job_active=lambda jid: status["active"])

    send(msg(OWNER, 2, **PHOTO))
    go(3)
    assert store[busy_key(OWNER)]["id"] == "job-1"
    go(4)
    assert len(started) == 1 and tg.texts_to(OWNER)[-1] == texts.BUSY
    status["active"] = False  # RunPod says the job finished
    go(5)
    assert len(started) == 2

    def broken(jid):
        raise RuntimeError("runpod down")

    handle_update(msg(OWNER, 6, **VOICE), State(store), tg, start_job=start, now=lambda: clock[0], job_active=broken)
    assert len(started) == 3  # an unknown status never blocks the user


def test_space_errors_become_friendly_messages():
    from bot.space_client import GpuBusyError, QuotaError, _classify
    assert isinstance(_classify("NO_FACE: no usable frontal face"), render.NoFaceError)
    too = _classify("TOO_LONG: 300")
    assert isinstance(too, render.TooLongError) and too.seconds == 300
    assert isinstance(_classify("BAD_INPUT: cannot decode"), render.BadInputError)
    assert isinstance(_classify("You have exceeded your free GPU quota (60s requested vs. 12s left)."), QuotaError)
    assert isinstance(_classify("No GPU was available after 60s"), GpuBusyError)
    assert _classify("something else") is None

    for error, reply in ((QuotaError("q"), texts.QUOTA), (GpuBusyError("b"), texts.GPU_BUSY)):
        tg, store = FakeTelegram(), {busy_key(OWNER): 1.0}

        def boom(*a, _e=error, **k):
            raise _e

        jobs.run_job(_job(), tg, State(store), render_fn=boom)
        assert tg.texts_to(OWNER) == [reply] and busy_key(OWNER) not in store


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")
def test_space_renderer_calls_generate(tmp_path, monkeypatch):
    import sys
    import types

    from bot.space_client import SpaceRenderer
    clip = tmp_path / "result.mp4"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=size=320x240:rate=25:duration=2",
                    "-pix_fmt", "yuv420p", str(clip)], check=True)
    calls = {}

    class FakeClient:
        def __init__(self, src, token=None, verbose=True, download_files=None):
            calls["init"] = (src, token)

        def predict(self, *args, api_name=None):
            calls["predict"] = (args, api_name)
            return {"video": str(clip), "subtitles": None}, {"seconds": 2.0, "backend": "torch-cuda"}

    fake = types.ModuleType("gradio_client")
    fake.Client, fake.handle_file = FakeClient, lambda p: ("file", p)
    monkeypatch.setitem(sys.modules, "gradio_client", fake)
    sr = SpaceRenderer("rabye87/krouf-avatar", "hf_x")
    monkeypatch.setattr(sr, "ensure_running", lambda: None)
    out = tmp_path / "out.mp4"
    stats = sr(tmp_path / "face", "image", tmp_path / "voice", out, tmp_path)
    assert calls["init"] == ("rabye87/krouf-avatar", "hf_x") and calls["predict"][1] == "/generate"
    assert calls["predict"][0][2] == "image" and out.exists() and stats["width"] == 320 and stats["seconds"] == 2.0

    def quota(*a, **k):
        raise RuntimeError("ZeroGPU quota exceeded: You have exceeded your free GPU quota")
    FakeClient.predict = quota
    from bot.space_client import QuotaError
    with pytest.raises(QuotaError):
        sr(tmp_path / "face", "image", tmp_path / "voice", out, tmp_path)
