# Backend: FastAPI + agent harness. Includes node/npm and uv so stdio MCP servers (npx / uvx) from the catalog can run.
FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PIP_NO_CACHE_DIR=1
RUN apt-get update && apt-get install -y --no-install-recommends nodejs npm git ca-certificates curl \
    && rm -rf /var/lib/apt/lists/* && pip install uv
WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt
# Optional local speech-to-text (Whisper). Never fails the build: without it the Voice setting just reports "not installed". --build-arg WITH_WHISPER=0 to skip.
ARG WITH_WHISPER=1
RUN if [ "$WITH_WHISPER" = "1" ]; then pip install faster-whisper || echo "faster-whisper could not be installed; local Whisper disabled"; fi
# Optional local voice for calls (Kokoro, open weights). Model files (~350 MB) download on first use into /data/kokoro. --build-arg WITH_KOKORO=0 to skip.
ARG WITH_KOKORO=1
RUN if [ "$WITH_KOKORO" = "1" ]; then pip install kokoro-onnx || echo "kokoro-onnx could not be installed; local voice disabled"; fi
COPY app ./app
COPY scripts ./scripts
COPY data ./data
# Connector registry (docs/registry.md): downloaded at build time so the list is there even offline. Never fails the build; the server
# downloads it again on start when it is missing, and the URL can be changed in the app (Connectors → Registry).
ARG REGISTRY_URL=
RUN if [ -n "$REGISTRY_URL" ]; then curl -fsSL --max-time 60 "$REGISTRY_URL" -o /app/registry.json || echo "registry download failed; the server will retry"; fi
RUN useradd -m -u 10001 agent && mkdir -p /data/workspace /data/workspaces /data/whisper /data/kokoro && chown -R agent:agent /data /app
USER agent
ENV WORKSPACE_DIR=/data/workspace HOME=/home/agent
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=5s --start-period=20s --retries=5 CMD python -c "import urllib.request as u;u.urlopen('http://127.0.0.1:8000/health',timeout=3)"
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
