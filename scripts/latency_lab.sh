#!/bin/sh
# Run scripts/latency_lab.py in a worker-image container limited to the PS1 VM
# budget (4 vCPU, 8 GB). Extra env: pass VAR=value pairs before the label, e.g.
#   sh scripts/latency_lab.sh ASR_BEAM_SIZE=1 -- beam1 --vad-streams 4
set -eu
cd "$(dirname "$0")/.."
envs=""
while [ "$#" -gt 0 ] && [ "$1" != "--" ]; do envs="$envs -e $1"; shift; done
[ "$#" -gt 0 ] && shift
label="${1:-run}"; [ "$#" -gt 0 ] && shift
MSYS_NO_PATHCONV=1 docker run --rm --cpuset-cpus=0-3 --memory=8g \
  -v ps1_one_command_windows_docker_ready_offline-models:/models \
  -v "$(pwd -W 2>/dev/null || pwd)/worker:/app/worker:ro" \
  -v "$(pwd -W 2>/dev/null || pwd)/scripts:/app/scripts" \
  -v "$(pwd -W 2>/dev/null || pwd)/benchmark-fixtures:/tmp/fixtures:ro" \
  -v "$(pwd -W 2>/dev/null || pwd)/results:/results" \
  -e ASR_MODEL=small -e ASR_CPU_THREADS=4 -e OMP_NUM_THREADS=4 -e OPENBLAS_NUM_THREADS=1 \
  -e ARGOS_PACKAGES_DIR=/models/argos/packages -e ARGOS_DEVICE_TYPE=cpu -e ASR_BEAM_SIZE=3 \
  $envs -w /app ps1_one_command_windows_docker_ready-worker \
  python -m scripts.latency_lab --label "$label" --out /results/latency_lab.jsonl "$@" 2>&1 \
  | grep -E "SUMMARY|Error|error|Traceback"
