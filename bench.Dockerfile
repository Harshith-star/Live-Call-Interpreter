# Runs a deterministic browser test from a separate client container.
# Docker pulls and builds this image only when the user selects Benchmark.
FROM mcr.microsoft.com/playwright/python:v1.56.0-noble
ENV PYTHONUNBUFFERED=1 HF_HUB_DISABLE_TELEMETRY=1
WORKDIR /app
COPY requirements-benchmark.txt .
RUN python -m pip install --no-cache-dir -r requirements-benchmark.txt
COPY scripts ./scripts
ENTRYPOINT ["python", "scripts/benchmark_one_command.py"]
