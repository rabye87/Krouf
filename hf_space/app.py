"""Hugging Face ZeroGPU Space: a photo (or a short video) + speech -> lip-synced talking-head mp4.

The model is ampixa-talkinghead (Apache-2.0; a distilled Ditto + LivePortrait pipeline), full-quality renderer.
GPU time comes from the caller's free daily ZeroGPU quota; the Telegram bot calls `/generate` with the owner's token.
"""
import logging
import tempfile
from pathlib import Path

import gradio as gr
import spaces

from bot import render

logging.basicConfig(level=logging.INFO)

# The pinned weights are fetched once at startup (CPU), so no GPU time is spent downloading them.
WEIGHTS = ["common/defaults.json", "common/defaults.npz", "common/face_landmarker.task", "common/motion_extractor.pth",
           "common/appearance_extractor.pth", "common/hubert_student.pt", "common/lmdm_student.pt",
           "common/stitch_network.pth", "full/warp_student.pt", "full/decoder.pth"]
from ampixa_talkinghead import weights  # noqa: E402

for rel in WEIGHTS:
    weights.path(rel)

FPS = 25


def _audio_seconds(path):
    try:
        return render.probe(path)["duration"]
    except Exception:
        return float(render.MAX_AUDIO_SECONDS)


def gpu_seconds(source, audio, kind="image"):
    """GPU time to reserve: model setup + about 0.08 s per video frame, capped. Shorter reservations queue faster."""
    return int(min(300, 40 + _audio_seconds(audio) * FPS * 0.08))


@spaces.GPU(duration=gpu_seconds)
def generate(source, audio, kind="image"):
    if not source or not audio:
        raise gr.Error("BAD_INPUT: send a photo and an audio file")
    if kind not in ("image", "video"):
        raise gr.Error("BAD_INPUT: kind must be image or video")
    tmp = Path(tempfile.mkdtemp())
    out = tmp / "avatar.mp4"
    try:
        stats = render.render(source, kind, audio, out, tmp)
    except render.NoFaceError as e:
        raise gr.Error(f"NO_FACE: {e}")
    except render.TooLongError as e:
        raise gr.Error(f"TOO_LONG: {e.seconds:.0f}")
    except render.BadInputError as e:
        raise gr.Error(f"BAD_INPUT: {e}")
    return str(out), stats


with gr.Blocks(title="Rabye Avatar") as demo:
    gr.Markdown("# Rabye Avatar\nA front-facing photo (closed mouth) + a speech recording → a talking video. "
                "Only use your own face, or faces of people who agreed. Videos carry an AI-generated tag in their metadata.")
    with gr.Row():
        with gr.Column():
            source = gr.File(label="Photo (or a short video of the person)", type="filepath")
            audio = gr.File(label="Speech (any audio format, up to 2 minutes)", type="filepath")
            kind = gr.Radio(["image", "video"], value="image", label="Source type")
            button = gr.Button("Generate", variant="primary")
        with gr.Column():
            video = gr.Video(label="Result")
            stats = gr.JSON(label="Stats")
    button.click(generate, [source, audio, kind], [video, stats], api_name="generate")

if __name__ == "__main__":
    demo.queue(max_size=8).launch()
