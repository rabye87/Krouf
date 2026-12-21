"""Image build step: download the pinned weights into the image and render a moment of the bundled example, so a
broken install fails the build instead of the first real message.

  python warmup.py [seconds] [--gpu]    --gpu: fail unless the render ran on the GPU
"""
import subprocess
import sys
import tempfile
from importlib.resources import files
from pathlib import Path

from ampixa_talkinghead import Avatar

seconds = next((a for a in sys.argv[1:] if not a.startswith("--")), "0.4")
ex = files("ampixa_talkinghead.web").joinpath("examples")
with tempfile.TemporaryDirectory() as tmp:
    clip = Path(tmp) / "clip.wav"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(ex.joinpath("english_male_2.wav")), "-t", seconds,
                    str(clip)], check=True)
    avatar = Avatar(str(ex.joinpath("face15.jpg")), renderer="full")
    avatar.speak(clip, Path(tmp) / "out.mp4", gestures="auto")
    print("warm-up render:", avatar.last_stats)
    if "--gpu" in sys.argv and avatar.last_stats.get("backend") != "torch-cuda":
        raise SystemExit(f"the renderer is not on the GPU: {avatar.last_stats}")
