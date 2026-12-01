# Очередь тестов, сохранённая перед перезапуском ComfyUI (2026-12-01, 15:45)

Генерация остановлена (`/interrupt`), очередь сервера 0/0, мои раннеры сняты. Ниже — что уже посчитано, что осталось, и точные команды для запуска. Все раннеры ждут пустую очередь сами, повторный запуск безопасен.

## Уже посчитано (сохранять, не перезапускать)

| модель | режим | время | где в отчёте |
|---|---|---|---|
| `refgate_convrot` | 8 шагов LCM/simple, Cut 768×1344 | 325.8 с | `model_group_status.json` |
| `refgate_convrot` | 20 шагов res_multistep | 814.0 с — **недействительно** (правило: 20 шагов не используем) | там же |
| `refdelta` | 8 шагов LCM/simple | 472.5 с | там же |
| `refdelta` | pi4 (4 шага DWD) | 271.1 с | там же |
| `motiontie` | 8 шагов LCM/simple | 331.8 с | там же |
| `motiontie` | pi4 (4 шага DWD) | 190.4 с | там же |
| `10eros` (turbo) | 8 шагов LCM/simple | 451.9 с | там же |
| `handtie` | pi2 / 8 шагов LCM | 200.4 / 471.9 с | там же |
| `10eros` | pi4 цепочка `lock2` 4×124 | 914.0 с | `extend_modes_status.json` |
| `cleantie` | pi4 цепочка `lock2` 4×124 | 938.1 с | там же |
| `denomix` | pi4 цепочки `lock2`/`cut` | 925 / ~930 с | там же (модель выбыла) |

Числа пережигания (near-white, люма/насыщенность кожи) по этим прогонам сняты из MP4 — см. `scratch/skin/report3.txt` и контактные листы `scratch/skin/*.jpg`, `scratch/pi_ref/pi_ref_sheet_final.jpg`.

## Осталось сделать (в порядке приоритета)

1. **Продление на не-турбо базе `refdelta`** — цепочка `lock2` 4×124, pi4 (была в полёте):
   `python dev/experiments/extend_modes_matrix.py --model refdelta --gen pi4 --chains lock2 --segments 4 --frames 124 --commit`
2. **Варианты продления против штатного H3Studio Extend на `handtie`** (правило: без Cut-цепочек):
   ```
   --model handtie --gen pi4 --chains lock2 --segments 4 --frames 124            # база
   ... --set "level_lock=false"        # накопление яркости пост-обработкой
   ... --set "video_ramp_frames=4"     # re-noise кадра в залоченном перекрытии
   ... --set "continuity_ref=false"    # не тащить предыдущий кадр в conditioning
   --model handtie --gen pi4 --chains ov1 --segments 4 --frames 124              # перекрытие 1 блок
   ```
3. **VEDA (FP8, Ref2VA) скрины — НЕ ВЫПОЛНЕНЫ** (сервер остановили до старта задачи: `refgate_convrot` записан как `timeout 12.05 с`, `cleantie` упал `ConnectionRefusedError`). 124 кадра, 768×1344, kitchen + VEDA:
   ```
   --only refgate_convrot --steps 8 --sampler lcm --piflow 0 --no-sparse --veda
   --only cleantie       --steps 4 --sampler euler --piflow 4 --no-sparse --veda
   --only cleantie       --steps 8 --sampler lcm  --piflow 0 --no-sparse --veda
   ```
   `cleantie` временно возвращена из `_waste`; после тестов убрать обратно, если вердикт по речи не изменится.
4. **Повторить на `kitchen`** два скрина, которые успели пройти с SDPA (правило владельца: SDPA не рассматриваем): `refdelta` 8 шагов и `refdelta` pi4.
5. **`s3_raw`** (речь верная, pi4-совместима): 8 шагов LCM, pi4, цепочка продления 4×124.
6. **Ось ускорения (ещё не начата)** — база kitchen: `sage`, `flash` где совместимы; kitchen + VSA 10/20 % start .2; kitchen + SLA 10/13 %; kitchen + VEDA FP8; kitchen + Spark Fidelity/Speed topk .2 (`spark_dense_backend=kitchen`, заменяет VSA/VEDA); kitchen + `torch.compile` (cold/warm); memsave и unload_text_encoder OFF/ON. Для VSA/SLA — **свежая сессия ComfyUI** либо сначала правка `accel_sig` (sparse-поля в ключ не входят).
7. **Обязательный эталон**: `-1980-` Draft 8 + Refine 3 (LCM/simple → LCM/linear_quadratic, denoise 0.30, `refine_identity_images=true`, learned upscaler) — без него победителя двухпроходного режима не объявлять.
8. Прочее из HANDOFF (DENO-матрица, Motion Context, Film Grain, память, аудио, полная регрессия) — см. `dev/experiments/TESTS-TODO.md`.

## Устойчивость раннеров

`api()` в обоих раннерах теперь делает 3 повтора с паузой 10/20 с (`time.sleep`), поэтому остановка или перезапуск ComfyUI больше не убивает очередь — раннер дождётся сервера. В отчёт пишется поле `veda` (путь предиктора), чтобы отличать VEDA-прогоны.

## Действует после перезапуска ComfyUI

`_run_metrics.jsonl` (время отрезка, пик CUDA allocated/reserved, шаги/сэмплер/piflow, attention/sparse/veda/spark, overlap/lock/level_lock/video_ramp/continuity_ref) и `_clip_stats.jsonl` (near-white, клиппинг, люма, контраст, насыщенность) — обе правки TEMP, активируются рестартом.
