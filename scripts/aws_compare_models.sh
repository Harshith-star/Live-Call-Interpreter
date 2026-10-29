#!/usr/bin/env bash
# Run the incremental latency test once per setting, back to back, with CPU
# usage and steal (hypervisor throttling) sampled every 5 s for each run.
#   sudo bash scripts/aws_compare_models.sh <label> <VOSK_MODEL_EN> <VOSK_MODEL_HI> <extra> [...]
# <extra> is '-' or comma-separated settings, e.g. RESCORE_EN=whisper-base.en,RESCORE_THREADS=1
set -euo pipefail
cd "$(dirname "$0")/.."
while [ "$#" -ge 4 ]; do
  label="$1"; en="$2"; hi="$3"; extra="$4"; shift 4
  [[ "$label" =~ ^[a-zA-Z0-9_-]+$ ]]
  settings=()
  if [ "$extra" != "-" ]; then
    IFS=',' read -ra settings <<< "$extra"
    for s in "${settings[@]}"; do [[ "$s" =~ ^RESCORE_(EN|HI|THREADS)=[a-zA-Z0-9._-]*$ ]]; done
  fi
  vmstat -n 5 > "results/${label}.vmstat" &
  sampler=$!
  env "${settings[@]}" VOSK_MODEL_EN="$en" VOSK_MODEL_HI="$hi" \
    bash scripts/run_aws_latency.sh 60 2 "${label}.json" > "results/${label}.log" 2>&1 || true
  kill "$sampler"
done
echo ALL_DONE > results/compare.done
