# Список тестов (сводка на 2026-12-01)

Собрано из: (1) исходной просьбы в чате, (2) разделов HANDOFF.md — DENO-задания, Motion Context, GPU-матрица A–G, эталон `-1980-`, матрица ускорения, (3) уточнений владельца, добавленных в HANDOFF сегодня. Ничего не потеряно: всё, что просили, ниже с пометкой состояния.

Состояния: `[ ]` не сделано · `[~]` в работе/частично · `[x]` сделано · `[!]` заблокировано

---

## 1. Исходная просьба (главная линия дня)

- `[~]` **Тесты на видео с переходами 4–5 сегментов, человек по референсу.** Референс `output/h3_sheet_00016.png` → скопирован в `input/ref_person.png`. Цепочки по 4×124 кадра падают в `output/h3labstudio/ext_*`; инструмент `dev/experiments/extend_modes_matrix.py`.
- `[~]` **Генерация pi 4 шага** (`final_mode=full`, `piflow_steps=4`, адаптер `models/loras/pi_h3_4step_dwd_adapter_int8_convrot.safetensors`).
- `[~]` **Сравнить режимы продления.** Реализованы `lock2` (extend + залоченный стык), `free2` (extend без лока), `ov1` (overlap 1 блок), `cut`. Пока реально прогнаны только `lock2` и частично `cut`.
- `[~]` **Выявить причину пережигания: модель или режим продления.** Есть первые числа (см. §6). Полный вывод — после cut-цепочки и Cut-пилота A/B/C/D.
- `[!]` **Сравнить три названные модели.** На диске: `10Eros…orthfix_int8` (взято вместо `hybrid-int8_HQ`, владелец подтвердил), `dasiwa…graviton_int8_row-wise_convrot_runtime_mixed` — **файла нет**, `minimax_h3_ref2va_pruned_int8_convrot.safetensors` — под таким именем нет (есть `RefGate_Pruned_INT8_convrot`).
- `[ ]` **Тест турбо-модели: 1 этап, 8 шагов, LCM/simple, 8–12 шагов с 10 % VSA или 13 % SLA на всех блоках, старт 0.2.** 8 шагов + VSA 10 %/0.2 реализованы в раннере (`--gen t8lcm --sparse vsa:10:0.2`), 13 % SLA — отдельная пара, не запускалась.
- `[ ]` **Если причина в режиме продления — искать решения.** Не начиналось.

## 2. HANDOFF: DENO (задания 1–6)

- `[ ]` Проверить актуальное дерево и итог дополнительной регрессии; перезапуск ComfyUI только при пустой очереди; Ctrl+F5; убедиться, что зарегистрированы `DenoMiniMaxH3TiledSampler` и `DenoFilmGrain`; проверить в Settings → Generation → Low Res → High Res режим High Res mode и параметры тайлов; диалог Save Video; отсутствие зерна на исходных клипах.
- `[x]` Проверить заголовки/контракт трёх чекпоинтов без загрузки модели (сделано, см. §5).
- `[ ]` **A/B/C на трёх моделях (6 прогонов):** A = split 4+4 1 МП, B = clean 4+4, C = tiled 4+4 — с записью фактических sigmas, denoise, seed, resolution, tiles, overlap, phase time, wall time, peak VRAM, `model_calls` DENO, `audio_equal`.
- `[!]` **Отдельно сравнить B vs C — влияние тайлинга.** Сейчас сравнение невозможно: режим и размеры тайлов на выход не влияют (дефект, §5).
- `[ ]` **D = tiled 8+3 2 МП, E = clean 8+3 2 МП** (total steps 11 + соответствующий `lowhigh_low_steps`) — только после того, как начальная матрица проходит.
- `[ ]` **DENO-сэмплер:** прогресс/ETA/cancel на реальной генерации (не менять DENO); отдельные Cut/Extend; frozen video/audio mask; Resume; входные voice refs; целостность латента; lip-sync.
- `[!]` **pi4:** проверять только на доказанно совместимом pruned-чекпоинте, не складывать с вмерженным Turbo, не обходить guard (код намеренно запрещает Clean/Tiled с DWD). Нужен отдельный тест контракта.
- `[ ]` **Text encoder unload OFF/ON A/B:** peak VRAM, время encode/load на следующих отрезках, cache hit, отсутствие выгрузки diffusion/VAE.
- `[ ]` **Film Grain:** same seed/chunk sizes, streaming и classic, save prefix/range, integrity длительности и PCM, старый полный MP4 не переиспользуется при другом grain.
- `[ ]` **Аудио:** карточки, 2/3 голоса, смешанные refs, отсутствующие слоты; writer energy на реальной русской песне.
- `[ ]` После тестов: записать результаты в HANDOFF, полный `pytest tests/` + Node harnesses. CPU mocks за GPU-качество не выдавать.

## 3. HANDOFF: Motion Context (GPU-матрица / приёмка)

- `[ ]` Baseline 3 Extend-клипа против Masked Hold; native SOL/SLA отдельная ветка Sparse Hold (24/48) только при установленной ноде; VEDA A/B и pi4 отдельно, guard не обходить.
- `[ ]` Geiru off/on на 3–5 продолжениях, одинаковая доставляемая длина; AV latent 5k+2 / 17k+5 px, аудио-тики, абсолютные таймкоды русской песни, budget warnings, Cut/freeze/last clip; сравнить лицо/фон у стыка и после trim.
- `[ ]` Drafts 0.5 МП → обычный refine против Chain Tiled 1 МП → затем 2 МП: одинаковые draft keys, high sigmas/seed, `torch.equal` защищённого перекрытия + аудио, cache hit на повторе и после stop/resume; прогресс/ETA/cancel DENO; профили 16/24 ГБ, peak allocated/reserved, время, сетка швов.
- `[ ]` VAE pre-roll off/17/34: RGB перекрытия, яркость, motion probe.
- `[ ]` Disk Decode: прерывание после первого чанка, рестарт, точное число кадров/аудио, пик RAM, дисковый расход, границы против полного декода.
- `[ ]` Audio overlap probe на сырой речи и на песне; известные сдвиги, level step/freeze; writer на реальной серии.
- `[ ]` Проверить UI auto GPU, сохранение пресетов; после GPU-тестов полный `pytest tests/` + Node harnesses.

## 4. HANDOFF: обязательный этап и финальные цели

- `[ ]` **Короткое A/B со стандартом (приоритет над длинными сериями).** Фикстура: 3×124 кадра, два Extend с перекрытием 22, итог 328 кадров; две сцены (русская речь + вывеска; танец + вокал). Таблица пар: текущий Extend vs Geiru +17; Extend vs Masked Hold; SOL/SLA без Sparse Hold vs +24/+48; VAE decode vs pre-roll 17/34; VAE decode vs Disk Decode; HiRes refine 0.5 МП vs Chain Tiled 1 МП; ручной Tiled preset vs Auto GPU tile preset; Split 4+4 vs Clean 4+4 и Tiled 4+4.
- `[ ]` Обязательные измерения по каждому отрезку и цепочке (wall до предпросмотра, conditioning/model load, sampling Low/High отдельно, upscale, decode, save, peak CUDA allocated/reserved, RAM, размер кэша, кадры, аудиосэмплы, seconds/step, seconds/delivered second, Δ% B против A, warm resume).
- `[ ]` Оценка качества: MP4 всех отрезков и склейка, контактные листы начало/середина/конец и по 12 кадров с каждой стороны стыков, слепая шкала 1–5 (лицо, текст, движение, стыки, липсинк, промт) + motion probe, overlap MAE, luma step, static fraction, audio correlation/lag/level.
- `[ ]` Отчёт: строка на пару + CSV/JSON с измерениями; вердикты лучше/компромисс/без улучшения/хуже/blocked.
- `[ ]` **Финальная цель:** 1-pass baseline против двухпроходных кандидатов (Split/Clean/Tiled/Chain Tiled) против pi-Flow; таблица победителей по моделям и GPU; один рекомендованный 2-pass по умолчанию; победителя заранее не выбирать.
- `[ ]` **Эталон `-1980-`:** Draft 8 шагов, scale 0.55, LCM/simple → Refine 3 шага, LCM/linear_quadratic, denoise 0.30, `refine_identity_images=true`, learned upscaler `h3_upscaler_sharpness_2000steps_v0.1_fp32`, 768×1344; короткий отбор против 1-pass и против Split/Clean/Tiled 4+4 и Chain Tiled; отдельно A/B FP8 против BF16 предиктора; рецепт не подменять.
- `[ ]` UI policy: три основных режима (Classic, лучший 2-pass, pi-Flow) + Advanced Modes со своими guard'ами; ничего не удалять до результатов.

## 5. Факты и дефекты, найденные сегодня (нужны для отчёта)

- `[x]` **pi4-совместимость по заголовкам safetensors:** совместимы `10Eros…orthfix_int8`, `MiniMax-H3_DenoMix_ref2va_pruned_int8_v3`, `Minimax-h3_Singularity_ref2va_Pruned_v1.3_int8`, `cleantie_v2Sing…`, `handtie_v2Sing…`, `quantfunc_int4_r64_base`, `s3_raw_int8`; **не совместимы** `RefGate_Pruned_INT8_convrot` и `hybrid_Turbo V3.0_RefGate_Pruned_INT8` (AdaLN `96768×17`).
- `[x]` **Provenance по метаданным:** `10Eros…orthfix_int8` — Turbo влита (`source_a = minimax_h3_ref2va_pruned_bf16`, `source_b = 10Eros_Max_8stepTurbo_v1.0_hybrid`, alpha 1.0) + `ref2va_orth_patch` против Sulphur-3. `DenoMix` и `Singularity Pruned v1.3` — **метаданных нет**, чистой базой не называть. `RefGate_Pruned_INT8_convrot` — источник `minimax_h3_hybrid_plan2a_video_attn_gate075to100_pruned_f32curve`. Чистого non-Turbo Ref2VA pruned локально нет → `BLOCKED/observational`.
- `[!]` **Дефект: режим и тайлы не влияют на выход.** 7 прогонов (split/clean/tiled при тайлах 896×704, 512×512, 1408×768, `final_mode=luna`, 6 с, 1 МП) дали побитово одинаковые латент и MP4, время 379.7–384.1 с. Требует разбора (маркеры `_dbg` → `output/h3labstudio/_high_mode_debug.jsonl`).
- `[~]` Временная диагностика: `_dbg(...)` в `h3s_luna/luna_two_pass.py` и `h3s_gen.py`, `_clip_stats(...)` в `h3s_gen.decode_video` (сырые float-статистики пережигания → `output/h3labstudio/_clip_stats.jsonl`). **Помечено TEMP, в git не коммитить, убрать после разбора.** `_clip_stats` требует перезапуска ComfyUI.
- `[ ]` Исправить/изолировать `h3s_accel.accel_sig`: sparse-настройки (sparse, method, keep, start) не входят в ключ, хотя Resolver использует его для кэша пропатченной модели. Плюс лог `sparse(vsa …)` печатает vsa даже при SLA.

## 6. Что уже прогнано (данные не терять)

| Прогон | Результат |
|---|---|
| high_mode split/clean/tiled × тайлы 512/896/1408, DenoMix?/hybrid, 6 с 1 МП | успех, **все файлы идентичны** (`mp4 0b7d5beed73e`, латент `303bcbf86cc7`), 379.7–384.1 с |
| `ext_lock2_pi4_denomix_4x124` | успех, 925 с; лист `scratch/skin/sheet_denomix_extend.jpg` |
| `ext_lock2_pi4_10eros_4x124` | успех, 914 с; лист `scratch/skin/sheet_10eros_extend.jpg` |
| `ext_cut_pi4_denomix_4x124` | идёт (2 из 4 отрезков) |

Первые числа по пережиганию (pi4, 4×124, 1 МП, extend с залоченным стыком):

- **DenoMix (extend):** near-white 0.0015 → 0.0125 (×8), люма кожи 0.387 → 0.520 (**+34 %**), насыщенность кожи 0.20 → 0.25; самый большой скачок на 3-м стыке (+0.099).
- **10Eros orthfix (extend):** near-white 0.017 → 0.045 → 0.022, люма кожи 0.427 → 0.463 (**+8 %**), насыщенность +0.06 на первом стыке и дальше почти не растёт.
- **DenoMix (cut), 2 отрезка:** люма кожи 0.387 → 0.397 (**+2.5 %**) — при том же шаге цепочки на extend было +10 % → продление даёт вчетверо больший дрейф, чем независимые отрезки.

Наблюдение владельца глазами: на `denomix` изменение кожи видно, на `10eros` слабее — числа с этим согласуются.

## 7. Уточнения владельца, добавленные в HANDOFF сегодня (обязательны к исполнению)

- `[~]` **Короткий скрининг-клип перед длинными pi4-цепочками** (`dev/experiments/pi4_overexposure_probe.py`): один отрезок 124 кадра, 768×1344, Euler, CFG 1, shift 12/3, **dense = Comfy Kitchen** (SDPA исключён решением владельца), все ускорители выключены, без цветокоррекции и AV-кэша; A = не-турбо база 8 шагов LCM/simple, B = та же база + pi4, C = 10Eros (turbo влита) 8 шагов LCM/simple, D = 10Eros + pi4. **20 шагов не используем никогда** (turbo влита у этих чекпоинтов). **Нужен перезапуск ComfyUI** (статистика `_clip_stats`/`_run_metrics`).
- `[ ]` Затем повторить A/B на цепочке 3 отрезка с Extend, изолируя locked context против Cut, и только после этого вводить Spark/VEDA/VSA по одному.
- `[ ]` **Матрица ускорителей pi-Flow (отдельно от 8-step/HiRes):** база — **Comfy Kitchen** (PVT SDPA исключён), альтернативы `sage`/`flash` где совместимы; затем по одному VEDA Ref2VA FP8 (**BF16 исключён полностью** — предиктор несовместим с лоадером), Spark Fidelity topk .20, Spark Speed topk .20, VSA keep 10 % start .2, SLA keep 10 % start .2 (Spark scope = target-video); финалисты — Spark topk .30, VSA/SLA 20 %, SLA 13 % отдельной парой. Spark взаимоисключающ с VEDA/VSA/SLA — проверять фактический backend/fallback, а не флаги.
- `[ ]` Проверить фактическое число плотных и sparse вызовов на 4 шагах (`min_tokens=12288`, warmup): если клип полностью dense — парный тест 209 кадров только для этой ветки, одинаково для A и B.
- `[ ]` pi2 — отдельный отбор (`pi_h3_2step_dwd_adapter…`, `max_raw_t=.930`), не подменять pi4.
- `[ ]` torch.compile OFF/ON, TeaCache (сейчас отсутствует) не включать в 4-step матрицу; memsave и выгрузка энкодера — отдельные тесты памяти; Sparse Hold для pi4 не валидирован — guard не обходить.
- `[ ]` Доказать, что после загрузки DWD-адаптера hooks не потеряны и реально действуют во всех четырёх шагах (Resolver применяет accel до `piflow_patch_and_sigmas`); фиксировать steps, переданные Spark, число model evaluations, backend, kernel/fallback counters.
- `[ ]` RTX3090, затем RTX5060Ti при доступности; результаты между архитектурами не переносить автоматически.


### Latest user decision: simplify benchmark scope (2026-12-01)
Exclude PyTorch SDPA as a standalone benchmark candidate and recommended acceleration profile; the user considers it too slow. Use Comfy Kitchen as the dense baseline; compare SageAttention and FlashAttention where compatible, plus Kitchen + VEDA FP8, Spark Fidelity/Speed, VSA/SLA and other previously agreed optimizations. Apply this to Classic, two-pass and pi-Flow. Do not remove internal SDPA fallback required for compatibility or change existing projects. Exclude all dedicated Cut versus Extend comparisons. Evaluate continuation variants against the standard H3Studio Extend on the same short chain (3-4 x 124 frames), comparing quality, time, seam stability, overexposure and VRAM. A single independent short clip may still be used for model/accelerator screening; do not run a separate Cut chain as a control. This supersedes older matrices requiring SDPA or Cut-vs-Extend. Do not interrupt the active GPU job or delete existing results.


### Latest user decision: shortlist two checkpoints per generation family (2026-12-01)
Goal: narrow the tested checkpoints to TWO finalists for pi-Flow and TWO finalists for Turbo two-pass (primary + reserve in each family). Do not declare a winner in advance. For pi-Flow prefer verified non-Turbo Ref2VA-compatible pruned hybrids with actual DWD compatibility, including Ref-Delta r1024 and Hybrid B25-49 if available; other eligible models only if not excluded by the owner. Turbo group: Hybrid Turbo V3, 10Eros Orthfix, RefGate ConvRot (verify Turbo provenance; do not assume from group label), and other owner-approved compatible checkpoints. Use the exact approved -1980- Draft 8 + Refine 3 recipe as initial two-pass reference, then compare alternative algorithms only after the high_mode defect is resolved. Rank checkpoints within each family, not pi4 versus Turbo as a model-only ablation. First screen one 124-frame 768x1344 clip using Kitchen dense, same reference, seed, prompt appropriate to actual duration; then select promising candidates and compare standard H3Studio Extend chains 3-4 x 124, with second seed and music scenario for finalists. Respect owner pronunciation verdicts; no automated speech scoring. Reject critical face/identity drift, overexposure, frozen motion, bad seams, broken audio, incompatible runtime or unacceptable pronunciation. Record visual quality, total wall time, peak VRAM, actual acceleration/backend, and stability. Prefer one best quality/speed balance and a useful reserve with a distinct advantage (quality, speed or VRAM); if fewer than two qualify, report that rather than force a selection. Compare acceleration recipes on shortlisted checkpoints instead of exhaustively testing every model with every accelerator. No standalone PyTorch SDPA, no Cut-vs-Extend comparisons, no VEDA BF16, no PDD/RTX; preserve existing projects and other selectable models. User has not authorized deleting non-finalists. Do not interrupt existing GPU jobs. Final report: two ranked pi candidates and two ranked Turbo two-pass candidates, evidence and recommended recipe per model/GPU, or explicit blockers.


### Priority clarification: generation algorithms remain the main objective (2026-12-01)
The two-checkpoint-per-family shortlist is ADDITIONAL, not a replacement goal and not a prerequisite that postpones the main task. The primary objective remains a controlled comparison of generation modes, continuation methods and acceleration recipes, leading to three simple main UI modes: Classic, best two-pass, and pi-Flow. Try to identify two suitable checkpoints for pi-Flow and two for Turbo/two-pass as representative test platforms. Use the representative models to compare generation algorithms WITHIN each model at fixed seed, refs, target resolution, delivered duration and audio; compare total end-to-end time, quality, seams and VRAM. For Turbo compare Classic native one-pass, exact -1980- Draft 8 + Refine 3, Split/Clean/Tiled 4+4 and Chain Tiled Refine where compatible, resolve high_mode defect first. For pi compare pi2/pi4 with their own correct adapters and native reference on compatible non-Turbo models; do not stack Turbo and pi. Compare supported acceleration recipes on the representative models, including Kitchen + VEDA FP8, Spark, VSA/SLA; test standard H3Studio Extend against continuation improvements. No standalone SDPA, no Cut-vs-Extend, no VEDA BF16, no PDD/RTX. Do not spend the whole GPU budget ranking models or wait for a perfect shortlist before starting useful mode comparisons; proceed with confirmed compatible representatives and update shortlist from evidence. Preserve previous mandatory algorithm/acceleration/continuation tasks, user verdicts, approved -1980- reference and advanced modes. The final deliverable is primarily a ranked generation-mode comparison and recommended configurations, with the two models per family as a secondary outcome. No production settings, active jobs or existing results changed.
