# План: лучшие режимы генерации, продления и ускорения (2026-12-01)

Три независимых оси. Правило: сначала **скрининг на одном Cut-отрезке 124 кадра, 768×1344, dense, один seed/промпт/референс** (~2–8 мин на прогон), финалисты — на цепочке 3–4×124 с продлением. Ничего не объявляется победителем без реальных видео и без одинаковых условий внутри пары.

Метрики автоматически: `output/h3labstudio/_run_metrics.jsonl` (время отрезка, пик CUDA allocated/reserved, шаги, сэмплер, piflow, attention/sparse/veda/spark, overlap/lock/level_lock/video_ramp/continuity_ref) и `_clip_stats.jsonl` (сырые float: near-white, клиппинг, средняя люма, контраст, насыщенность). Оба пишутся только после перезапуска ComfyUI.

Модели: `cleantie` и `handtie` — не-турбо гибриды FL2VA+Singularity Ref2VA (pi4-совместимы), `10eros` — turbo-влита, `denomix`/`singularity_pruned`/`s3_raw` — ref-базы без метаданных, `refgate_convrot`/`hybrid_turbo_v3` — pi4-закрыты раскладкой AdaLN.

---

## Ось 1. Режимы генерации (что генерировать)

| # | Режим | Настройки | Статус |
|---|---|---|---|
| G1 | **pi2** (2 шага DWD) | `piflow_steps=2`, `steps=2`, Euler, `max_raw_t=.93` | `[x]` cleantie 190 с, handtie 200 с |
| G2 | **pi4** (4 шага DWD) | `piflow_steps=4`, `steps=4`, Euler, `.96` | `[~]` есть на цепочках; одиночный Cut для cleantie/handtie — в очереди |
| G3 | **8 шагов LCM/simple** | `steps=8`, LCM (встроенный turbo) | `[x]` cleantie 472 с, handtie 472 с, 10eros 452 с |
| G4 | **native 20 шагов** `res_multistep` | без turbo/pi | `[ ]` в очереди для cleantie/handtie |
| G5 | **Draft→Refine 8+3** (эталон -1980-) | draft 8 шагов scale 0.55 LCM/simple, refine 3 шага LCM/linear_quadratic, denoise 0.30, `refine_identity_images=true` | `[ ]` обязателен как эталон |
| G6 | Low Res→High Res 4+4 (split/clean/tiled) | `final_mode=luna`, `high_mode=split/clean/tiled` | `[!]` дефект: режим и тайлы на выход не влияют (7 одинаковых прогонов) |

Критерии: время до готового видео, пик VRAM, стабильность (без мерцания/залипания), лицо/текст/движение, соответствие промту, точная длительность и звук.

## Ось 2. Режимы продления (как склеивать)

| # | Вариант | Проверка | Статус |
|---|---|---|---|
| E1 | `lock_overlap=true`, `overlap_blocks=2` (база) | — | `[x]` denomix +34 % по люме кожи за 4 отрезка |
| E2 | `overlap_blocks=1` | меньше переносимого контекста | `[~]` в очереди |
| E3 | `lock_overlap=false` | без залоченного перекрытия | `[ ]` |
| E4 | `video_ramp_frames=4` | re-noise кадра в конце перекрытия | `[~]` в очереди |
| E5 | `level_lock=false` | исключить накопление яркости пост-обработкой | `[~]` в очереди |
| E6 | `continuity_ref=false` | не тащить пережжённый кадр в conditioning | `[~]` в очереди |
| E7 | ~~`cut`~~ | **отдельные Cut-цепочки исключены владельцем**: результат уже известен (не пережигает) | `[x]` |

Правило сравнения (решение владельца): варианты продления сравниваются **против штатного H3Studio Extend** на одной и той же короткой цепочке 3–4×124 (качество, время, устойчивость стыка, пережигание, VRAM). Одиночный независимый клип допустим только для скрининга моделей/ускорителей — отдельную Cut-цепочку как контроль не гонять.

Главный вопрос оси: **убрать пережигание** при сохранении плавности стыка. Победитель — вариант без роста near-white/люмы кожи и без скачка на стыке.

## Ось 3. Режимы ускорения (чем ускорять)

Порядок из HANDOFF: сначала dense-бэкенд, затем по одному ускорителю. Никогда не складывать Spark/VEDA/VSA/SLA вместе.

**Важно (уточнение владельца): `kitchen` — это плотный бэкенд, его можно сочетать с другими ускорителями.** Так и устроен `h3s_accel.apply()`: `kitchen/sage/flash/pytorch` — базовое внимание, поверх него накладываются `sparse` (VSA/SLA) и `veda`; Spark идёт своим путём и **заменяет** VSA/VEDA за один прогон (у него свой плотный бэкенд: `spark_dense_backend = inherit | kitchen | sage | sdpa`). Проверено чтением кода, а не по названию.

Границы (из решения владельца от 2026-12-01): **PyTorch SDPA как отдельный кандидат исключён** (слишком медленный) — он остаётся только внутренним fallback для совместимости; **VEDA BF16 исключён полностью** (скачанный WanGP-предиктор несовместим с установленным лоадером), остаётся VEDA Ref2VA FP8.

| # | Шаг | Значения | Статус |
|---|---|---|---|
| A0 | база — **kitchen** (Comfy Kitchen INT8) | включён всегда, остальное накладывается сверху | `[~]` в раннерах переключено с `pytorch` на `kitchen` |
| A1 | альтернативные плотные бэкенды | `sage`, `flash` — где совместимы (SDPA не рассматриваем) | `[ ]` |
| A2 | kitchen + разреженность | VSA keep 10 % / 20 %, start 0.2; SLA 10 % / 13 % | `[~]` VSA 10 %/0.2 заложена флагом `--sparse` |
| A3 | kitchen + VEDA | Ref2VA FP8 (BF16-предиктора локально нет → BLOCKED для BF16) | `[ ]` |
| A4 | kitchen + Spark | Fidelity topk .2, Speed topk .2, scope target-video, `spark_dense_backend=kitchen`; **заменяет VSA/VEDA** | `[ ]` |
| A5 | kitchen + torch.compile | OFF/ON (cold/warm отдельно) | `[ ]` |
| A6 | память | memsave, unload_text_encoder OFF/ON (на базе kitchen) | `[ ]` |
| A7 | комбо для финалистов | kitchen + VSA/SLA + compile; kitchen + Spark + compile — только после одиночных прогонов | `[ ]` |

Обязательно фиксировать **фактическое** число вызовов модели и backend, а не только флаги: при 4 шагах короткий клип может уйти в dense (`min_tokens=12288`), тогда ускорения нет. Если так — парный тест 209 кадров только для этой ветки.

---

## Порядок исполнения

1. Скрининг генерации G2/G4 на cleantie и handtie (в очереди).
2. Варианты продления E2–E6 на победителе генерации (E4–E6 уже в очереди на cleantie).
3. Эталон G5 (Draft→Refine 8+3 из проекта -1980-) и сравнение с победителем — без него победителя не объявлять.
4. Скрининг ускорения A1→A4 по одному параметру на победителе G+E.
5. Финалисты — на цепочке 3–4×124, второй seed, слепая оценка по контактным листам.

Ограничения: `_run_metrics`/`_clip_stats` — TEMP-диагностика, включается перезапуском ComfyUI; pi4 на не-FL2VA базе вне официальной спецификации pi-H3 (см. раздел сверки в HANDOFF) — помечать как `observational`.


### Latest user decision: simplify benchmark scope (2026-12-01)
Exclude PyTorch SDPA as a standalone benchmark candidate and recommended acceleration profile; the user considers it too slow. Use Comfy Kitchen as the dense baseline; compare SageAttention and FlashAttention where compatible, plus Kitchen + VEDA FP8, Spark Fidelity/Speed, VSA/SLA and other previously agreed optimizations. Apply this to Classic, two-pass and pi-Flow. Do not remove internal SDPA fallback required for compatibility or change existing projects. Exclude all dedicated Cut versus Extend comparisons. Evaluate continuation variants against the standard H3Studio Extend on the same short chain (3-4 x 124 frames), comparing quality, time, seam stability, overexposure and VRAM. A single independent short clip may still be used for model/accelerator screening; do not run a separate Cut chain as a control. This supersedes older matrices requiring SDPA or Cut-vs-Extend. Do not interrupt the active GPU job or delete existing results.
