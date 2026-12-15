#!/usr/bin/env bash
# R2 full run, W0-W9, the 14 analysed models one after another (CRP-S14, approved by Shlok 2026-12-15 "Yes, start it").
# Resumable: run_r2.py skips keys already written. Stop cleanly: touch runs/acme-v2/L/STOP
cd "$(dirname "$0")/../.."
for m in qwen2.5-0.5b-instruct qwen2.5-1.5b-instruct olmo2-1b-instruct olmo2-1b-sft olmo2-1b-dpo smollm2-1.7b-instruct \
         granite-3.3-2b-instruct phi4-mini-instruct qwen2.5-7b-instruct olmo2-7b-instruct mistral-7b-instruct-v0.3 \
         granite-3.3-8b-instruct olmo2-13b-instruct qwen2.5-14b-instruct; do
  [ -e runs/acme-v2/L/STOP ] && { echo "STOP before $m"; exit 3; }
  echo "$(date +%H:%M:%S) start $m"
  .venv/Scripts/python.exe -I analysis/acme_v2/run_r2.py --model "$m" --out runs/acme-v2/L > "runs/acme-v2/L/$m.log" 2>&1
  rc=$?; echo "$(date +%H:%M:%S) end $m exit $rc"
  [ $rc -ne 0 ] && { tail -5 "runs/acme-v2/L/$m.log"; exit $rc; }
done
echo "$(date +%H:%M:%S) all done"
