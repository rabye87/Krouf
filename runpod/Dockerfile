# GPU worker image for RunPod Serverless. Built and pushed to ghcr.io by .github/workflows/deploy.yml.
FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 DEBIAN_FRONTEND=noninteractive
# ffmpeg for audio/video; EGL/GLES/GL for MediaPipe's face landmarker; git for the pinned package install
RUN apt-get update \
 && apt-get install -y --no-install-recommends git ffmpeg libgl1 libegl1 libgles2 libglib2.0-0 \
 && rm -rf /var/lib/apt/lists/*

RUN pip install torch==2.5.1 --index-url https://download.pytorch.org/whl/cu121
# ampixa-talkinghead (Apache-2.0) at the revision its README pins as reviewed
RUN pip install "ampixa-talkinghead[torch] @ git+https://github.com/Ampixa/talkinghead.git@887c7fc0581cd58ec68ab5f3951722befa861109" \
        requests runpod==2.5.0

# Download the pinned weights into the image and check the whole pipeline once (CPU here; the build has no GPU)
COPY bot/warmup.py /opt/warmup.py
RUN python /opt/warmup.py 0.4
ENV AMPIXA_TH_WEIGHTS=/root/.cache/ampixa_talkinghead/weights HF_HUB_OFFLINE=1

WORKDIR /app
COPY bot /app/bot
COPY runpod/handler.py /app/handler.py
CMD ["python", "-u", "/app/handler.py"]
