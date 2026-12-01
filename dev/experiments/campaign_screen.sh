#!/usr/bin/env bash
# Скрининг-кампания: одна ось = один прогон, 124 кадра, 768x1344, Kitchen dense, без ускорителей.
# Правила: 20 шагов не используем; SDPA не рассматриваем; Cut-цепочек нет; порядок — модели, затем режимы pi.
# Запуск: bash dev/experiments/campaign_screen.sh   (раннеры сами ждут пустую очередь)
set -u
cd "$(dirname "$0")/../.." || exit 1
export COMFYUI_PATH="${COMFYUI_PATH:-H:/ComfyUI-Easy-Install/ComfyUI}"
P=H:/ComfyUI-Easy-Install/python_embeded/python.exe
MG=dev/experiments/model_group_matrix.py

run() { echo "== $*"; "$P" "$MG" "$@" --commit 2>&1 | grep -E 'QUEUED|DONE|error|Error' | tail -2; }

echo "### Фаза A1: 8 шагов LCM/simple — все модели (не-турбо режим тоже 8 шагов, помечать observational)"
for m in 10eros hybrid_turbo_v3 refgate_convrot motiontie singularity_full \
         singularity_pruned cleantie handtie s3_raw quantfunc_int4 refdelta; do
  run --only "$m" --steps 8 --sampler lcm --piflow 0 --no-sparse
done

echo "### Фаза A2: pi2 и pi4 на pi-совместимых (DWD-адаптеры 2/4 шага)"
for m in refdelta s3_raw handtie singularity_pruned quantfunc_int4 motiontie 10eros; do
  run --only "$m" --steps 2 --sampler euler --piflow 2 --no-sparse
  run --only "$m" --steps 4 --sampler euler --piflow 4 --no-sparse
done

echo "CAMPAIGN_SCREEN_DONE"
