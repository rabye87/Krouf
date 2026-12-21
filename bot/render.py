"""Photo (or short video) + speech -> lip-synced mp4, with ampixa-talkinghead (Apache-2.0, a Ditto/LivePortrait
derivative). Runs in the GPU container; also runs on CPU (slowly) for the CI smoke test."""
import json
import logging
import shutil
import subprocess
import time
from collections import OrderedDict
from pathlib import Path

log = logging.getLogger(__name__)

RENDERER = "full"  # the full-quality renderer (original decoder); the faster "realtime" one is slightly softer
MAX_VIDEO_SOURCE_SECONDS = 20
MAX_AUDIO_SECONDS = 120
TELEGRAM_VIDEO_LIMIT = 49 * 1024 * 1024


class NoFaceError(ValueError):
    pass


class BadInputError(ValueError):
    pass


class TooLongError(BadInputError):
    def __init__(self, seconds, limit):
        super().__init__(f"audio is {seconds:.0f} s, above the {limit} s limit")
        self.seconds, self.limit = seconds, limit


def _ffmpeg():
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    import imageio_ffmpeg  # ships with ampixa-talkinghead
    return imageio_ffmpeg.get_ffmpeg_exe()


def ffmpeg(*args):
    r = subprocess.run([_ffmpeg(), "-hide_banner", "-loglevel", "error", "-y", *map(str, args)],
                       capture_output=True, text=True)
    if r.returncode != 0:
        raise BadInputError(f"ffmpeg failed: {r.stderr.strip()[-500:]}")


def probe(path):
    """{"duration", "width", "height", "has_audio"} of a media file (ffprobe)."""
    exe = shutil.which("ffprobe")
    if not exe:
        raise RuntimeError("ffprobe not found")
    r = subprocess.run([exe, "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)],
                       capture_output=True, text=True)
    if r.returncode != 0:
        raise BadInputError(f"cannot read {Path(path).name}: {r.stderr.strip()[-300:]}")
    info = json.loads(r.stdout)
    video = next((s for s in info.get("streams", []) if s.get("codec_type") == "video"), {})
    return {"duration": float(info.get("format", {}).get("duration") or 0),
            "width": int(video.get("width") or 0), "height": int(video.get("height") or 0),
            "has_audio": any(s.get("codec_type") == "audio" for s in info.get("streams", []))}


def prepare_audio(src, dst):
    """Any audio (Telegram voice notes are OGG/Opus) -> 48 kHz mono 16-bit WAV. Returns its duration in seconds."""
    ffmpeg("-i", src, "-vn", "-ac", 1, "-ar", 48000, "-c:a", "pcm_s16le", dst)
    seconds = probe(dst)["duration"]
    if seconds < 0.3:
        raise BadInputError("the audio is empty or shorter than 0.3 s")
    return seconds


def prepare_image(src, dst):
    """Photo -> PNG with the EXIF rotation applied (OpenCV reads it), or BadInputError."""
    import cv2
    img = cv2.imread(str(src), cv2.IMREAD_COLOR)
    if img is None:  # formats OpenCV cannot open (e.g. some WebP/HEIC): let ffmpeg try
        ffmpeg("-i", src, "-frames:v", 1, dst)
        img = cv2.imread(str(dst), cv2.IMREAD_COLOR)
        if img is None:
            raise BadInputError("cannot decode the image")
        return dst
    if min(img.shape[:2]) < 128:
        raise BadInputError("the image is too small")
    cv2.imwrite(str(dst), img)
    return dst


def prepare_video_source(src, dst, max_seconds=MAX_VIDEO_SOURCE_SECONDS):
    """A short clip of the person -> 25 fps, silent H.264 (the frame rate the model animates at)."""
    ffmpeg("-i", src, "-t", max_seconds, "-an", "-vf", "fps=25,scale=trunc(iw/2)*2:trunc(ih/2)*2",
           "-c:v", "libx264", "-preset", "veryfast", "-crf", 16, "-pix_fmt", "yuv420p", dst)
    if probe(dst)["duration"] < 0.5:
        raise BadInputError("the video is too short")
    return dst


class AvatarCache:
    """The last few registered faces, so a second voice note for the same photo skips face setup."""

    def __init__(self, size=3):
        self.size, self.items = size, OrderedDict()

    def get(self, key):
        if key in self.items:
            self.items.move_to_end(key)
            return self.items[key]
        return None

    def put(self, key, avatar):
        self.items[key] = avatar
        self.items.move_to_end(key)
        while len(self.items) > self.size:
            self.items.popitem(last=False)


def make_avatar(source, renderer=RENDERER):
    from ampixa_talkinghead import Avatar
    try:
        return Avatar(str(source), renderer=renderer)
    except ValueError as e:
        if "face" in str(e).lower():
            raise NoFaceError(str(e)) from e
        raise BadInputError(str(e)) from e


def render(source_path, kind, audio_path, out_path, workdir, cache=None, key=None, renderer=RENDERER,
           max_seconds=MAX_AUDIO_SECONDS):
    """Render `audio_path` spoken by the face in `source_path` (kind "image" or "video") to `out_path`.

    Returns {"seconds", "took", "width", "height", ...}. Raises NoFaceError / BadInputError for bad inputs."""
    t0 = time.perf_counter()
    workdir = Path(workdir)
    wav = workdir / "speech.wav"
    seconds = prepare_audio(audio_path, wav)
    if seconds > max_seconds + 0.5:  # files sent as documents carry no duration, so check after decoding
        raise TooLongError(seconds, max_seconds)
    avatar = cache.get(key) if (cache is not None and key) else None
    if avatar is None:
        if kind == "image":
            src = prepare_image(source_path, workdir / "face.png")
        elif kind == "video":
            src = prepare_video_source(source_path, workdir / "face25.mp4")
        else:
            raise BadInputError(f"unknown source kind {kind!r}")
        avatar = make_avatar(src, renderer)
        if cache is not None and key:
            cache.put(key, avatar)
    # a photo gets speech-driven nods and tilts; a video keeps its own head motion
    avatar.speak(wav, out_path, gestures="auto" if kind == "image" else None)
    info = probe(out_path)
    stats = getattr(avatar, "last_stats", {}) or {}
    return {"seconds": round(info["duration"] or seconds, 1), "took": round(time.perf_counter() - t0, 1),
            "width": info["width"], "height": info["height"], "backend": stats.get("backend"),
            "ms_per_frame": stats.get("ms_per_frame")}


def fit_for_telegram(path, limit=TELEGRAM_VIDEO_LIMIT):
    """Bots may upload at most 50 MB: re-encode smaller if needed. Returns the path to send."""
    path = Path(path)
    if path.stat().st_size <= limit:
        return path
    small = path.with_name(path.stem + "_tg.mp4")
    ffmpeg("-i", path, "-vf", "scale='min(1280,iw)':-2", "-c:v", "libx264", "-preset", "veryfast", "-crf", 26,
           "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", small)
    return small


def example_inputs():
    """The portrait and speech clip bundled with ampixa-talkinghead (for tests and warm-up)."""
    from importlib.resources import files
    ex = files("ampixa_talkinghead.web").joinpath("examples")
    return Path(str(ex.joinpath("face15.jpg"))), Path(str(ex.joinpath("english_male_2.wav")))


def selftest(workdir, seconds=2.0, renderer=RENDERER):
    """Render the first `seconds` of the bundled example; returns (mp4 path, stats)."""
    workdir = Path(workdir)
    workdir.mkdir(parents=True, exist_ok=True)
    face, speech = example_inputs()
    clip = workdir / "example.wav"
    ffmpeg("-i", speech, "-t", seconds, clip)
    out = workdir / "selftest.mp4"
    stats = render(face, "image", clip, out, workdir, renderer=renderer)
    log.info("selftest: %s", stats)
    return out, stats


def preview_strip_b64(mp4, frames=3, height=360):
    """Base64 JPEG of a few frames side by side, printed in CI logs so a render can be checked without the artifact."""
    import base64
    import tempfile
    n = max(1, int(round(probe(mp4)["duration"] * 25)))
    picks = "+".join(f"eq(n\\,{int(i * (n - 1) / max(frames - 1, 1))})" for i in range(frames))
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "strip.jpg"
        ffmpeg("-i", mp4, "-vf", f"select='{picks}',scale=-2:{height},tile={frames}x1", "-frames:v", 1,
               "-fps_mode", "vfr", "-q:v", 5, out)
        return base64.b64encode(out.read_bytes()).decode()
