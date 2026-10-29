#!/usr/bin/env bash
# Run from the repository root after preparing models/ and benchmark-fixtures/.
set -euo pipefail
cd "$(dirname "$0")/.."
clips_per_language="${1:-60}"
streams="${2:-2}"
output_name="${3:-aws_incremental_two_streams_120.json}"
[[ "$clips_per_language" =~ ^[1-9][0-9]*$ && "$streams" =~ ^[12]$ ]]
[[ "$output_name" =~ ^[a-zA-Z0-9_-]+\.json$ ]]
mkdir -p results
docker run --rm --network none --cpus=2 --memory=6g \
  -v "$PWD/models:/models:ro" \
  -v "$PWD/benchmark-fixtures:/fixtures:ro" \
  -v "$PWD/results:/results" \
  -e STREAMING_MODEL_ROOT=/models/streaming \
  -e ARGOS_PACKAGES_DIR=/models/argos/packages \
  -e ARGOS_DEVICE_TYPE=cpu \
  -e VOSK_MODEL_EN="${VOSK_MODEL_EN:-vosk-model-small-en-us-0.15}" \
  -e VOSK_MODEL_HI="${VOSK_MODEL_HI:-vosk-model-small-hi-0.22}" \
  -e RESCORE_EN="${RESCORE_EN:-}" -e RESCORE_HI="${RESCORE_HI:-}" \
  -e RESCORE_THREADS="${RESCORE_THREADS:-1}" -e RESCORE_MODEL_ROOT=/models/rescore \
  ps1-latency-cpu --mode incremental --streams "$streams" \
  --per-language "$clips_per_language" --out "/results/$output_name"
