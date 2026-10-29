#!/usr/bin/env bash
# Run the incremental latency test once per model setting, back to back, with
# CPU usage and steal (hypervisor throttling) sampled every 5 s for each run.
#   sudo bash scripts/aws_compare_models.sh <label> <VOSK_MODEL_EN> <VOSK_MODEL_HI> [<label> <en> <hi> ...]
set -euo pipefail
cd "$(dirname "$0")/.."
while [ "$#" -ge 3 ]; do
  label="$1"; en="$2"; hi="$3"; shift 3
  [[ "$label" =~ ^[a-zA-Z0-9_-]+$ ]]
  vmstat -n 5 > "results/${label}.vmstat" &
  sampler=$!
  VOSK_MODEL_EN="$en" VOSK_MODEL_HI="$hi" bash scripts/run_aws_latency.sh 60 2 "${label}.json" > "results/${label}.log" 2>&1 || true
  kill "$sampler"
done
echo ALL_DONE > results/compare.done
