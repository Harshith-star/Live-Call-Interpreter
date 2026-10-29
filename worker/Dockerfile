FROM python:3.11-slim
ENV PYTHONUNBUFFERED=1 OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=1 ARGOS_DEVICE_TYPE=cpu
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 libsndfile1 ca-certificates && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements-api.txt requirements-worker.txt requirements-indictrans2.txt ./
ARG PS1_ENABLE_INDICTRANS2=0
RUN pip install --no-cache-dir -r requirements-worker.txt && \
    if [ "$PS1_ENABLE_INDICTRANS2" = "1" ]; then pip install --no-cache-dir -r requirements-indictrans2.txt; fi
COPY backend ./backend
COPY worker ./worker
COPY scripts ./scripts
CMD ["sh", "/app/worker/start.sh"]
