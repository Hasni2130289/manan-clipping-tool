FROM python:3.12-slim

LABEL org.opencontainers.image.title="Manan Clipping Tool"
LABEL org.opencontainers.image.description="Manan Clipping Tool — turn long YouTube and Facebook videos into 9:16 vertical clips with captions, hooks and CTAs"
LABEL org.opencontainers.image.version="0.2.3"

# ffmpeg (and ffprobe) are required at runtime; fonts for ASS captions.
RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg fonts-dejavu-core fontconfig \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
# faster-whisper pulls in ctranslate2 as a dependency.
RUN pip install --no-cache-dir -r requirements.txt

# Pre-download the Whisper tiny model at build time so the first
# transcribe call does not re-download it at runtime (and the model
# ships inside the image instead of being re-fetched per container).
# Best-effort: if Hugging Face is unreachable or rate-limited, the
# build still succeeds (the `||` swallows the failure) and the model
# is fetched lazily at runtime by the transcribe singleton instead.
RUN python -c "from faster_whisper import WhisperModel; WhisperModel('tiny', device='cpu', compute_type='int8')" \
    || echo "Whisper model pre-download failed — will download at runtime"

COPY . .

# Jobs (downloads / transcripts / clips) live under JOB_DIR inside the
# container by default. Mount a volume at /app/jobs to persist them.
ENV JOB_DIR=/app/jobs
ENV WHISPER_MODEL=tiny
ENV MAX_DURATION=14400
ENV MAX_FILE_MB=2048

EXPOSE 8000

CMD ["sh", "-c", "uvicorn server:app --host 0.0.0.0 --port ${PORT:-8000}"]
