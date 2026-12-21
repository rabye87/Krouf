"""Image build step on a T4 (run as a plain script, so the cached image layer only changes when this file does):
download the pinned weights into the image and render 2 s of the bundled example, so a broken install fails the
deploy instead of the first real message."""
import subprocess
import tempfile
from importlib.resources import files
from pathlib import Path

from ampixa_talkinghead import Avatar

ex = files("ampixa_talkinghead.web").joinpath("examples")
with tempfile.TemporaryDirectory() as tmp:
    clip = Path(tmp) / "clip.wav"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(ex.joinpath("english_male_2.wav")), "-t", "2",
                    str(clip)], check=True)
    avatar = Avatar(str(ex.joinpath("face15.jpg")), renderer="full")
    avatar.speak(clip, Path(tmp) / "out.mp4", gestures="auto")
    print("warm-up render:", avatar.last_stats)
    if avatar.last_stats.get("backend") in (None, "cpu", "torch-cpu"):
        raise SystemExit(f"the renderer is not on the GPU: {avatar.last_stats}")
