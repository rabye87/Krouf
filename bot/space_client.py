"""Render through the owner's Hugging Face ZeroGPU Space (hf_space/app.py) with the owner's token, so the GPU time
comes from his free daily ZeroGPU quota. Same signature as bot.render.render, so bot.jobs.run_job can use either."""
import logging
import shutil
import time

from . import render

log = logging.getLogger(__name__)


class QuotaError(RuntimeError):
    """The free daily ZeroGPU quota is used up."""


class GpuBusyError(RuntimeError):
    """ZeroGPU had no free GPU right now."""


def _classify(message):
    m = message or ""
    low = m.lower()
    if "NO_FACE" in m:
        return render.NoFaceError(m)
    if "TOO_LONG" in m:
        try:
            seconds = float(m.split("TOO_LONG:")[1].split()[0])
        except (IndexError, ValueError):
            seconds = render.MAX_AUDIO_SECONDS + 1
        return render.TooLongError(seconds, render.MAX_AUDIO_SECONDS)
    if "BAD_INPUT" in m:
        return render.BadInputError(m)
    if "quota" in low:
        return QuotaError(m)
    if "no gpu" in low or "gpu task aborted" in low or ("zerogpu" in low and "available" in low):
        return GpuBusyError(m)
    return None


class SpaceRenderer:
    def __init__(self, space_id, hf_token, on_wake=None, wake_timeout=600):
        self.space_id, self.token = space_id, hf_token
        self.on_wake = on_wake  # called once if the Space was asleep (to tell the user it will take longer)
        self.wake_timeout = wake_timeout

    def ensure_running(self):
        """Free Spaces sleep after a while without visits; wake this one and wait until it serves."""
        from huggingface_hub import HfApi
        api = HfApi(token=self.token)
        stage = api.get_space_runtime(self.space_id).stage
        if stage == "RUNNING":
            return
        log.info("Space %s is %s; waking it", self.space_id, stage)
        if self.on_wake:
            self.on_wake()
        if stage in ("SLEEPING", "PAUSED", "STOPPED"):
            api.restart_space(self.space_id)
        end = time.time() + self.wake_timeout
        while time.time() < end:
            stage = api.get_space_runtime(self.space_id).stage
            if stage == "RUNNING":
                return
            if stage in ("BUILD_ERROR", "RUNTIME_ERROR", "CONFIG_ERROR", "NO_APP_FILE"):
                raise RuntimeError(f"Space {self.space_id} is in state {stage}")
            time.sleep(10)
        raise RuntimeError(f"Space {self.space_id} did not start within {self.wake_timeout} s (last state {stage})")

    def __call__(self, source_path, kind, audio_path, out_path, workdir, cache=None, key=None):
        from gradio_client import Client, handle_file
        self.ensure_running()
        client = Client(self.space_id, token=self.token, verbose=False, download_files=str(workdir))
        try:
            video, stats = client.predict(handle_file(str(source_path)), handle_file(str(audio_path)), kind,
                                          api_name="/generate")
        except Exception as e:
            mapped = _classify(str(e))
            if mapped is not None:
                raise mapped from e
            raise
        path = video.get("video") if isinstance(video, dict) else video
        shutil.copyfile(path, out_path)
        info = render.probe(out_path)
        stats = dict(stats or {})
        stats.setdefault("seconds", round(info["duration"], 1))
        stats["width"], stats["height"] = info["width"], info["height"]
        return stats
