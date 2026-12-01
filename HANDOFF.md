# HANDOFF — H3ZeroStudio Lab (состояние на конец сессии)

Главный проект. Паки LongForge / H3ZeroStudio / BFSNodes — только источники идей.

## Проверенное состояние

- Репозиторий: `custom_nodes/ComfyUI-H3ZeroStudio-Lab`, ветка `main`.
- Тесты: полный прогон `pytest tests/` — зелёный, кроме двух LLM-тестов
  (`test_llm.py::ApiBackendTest::test_comfy_route_streams_chat`, `test_assist_studio.py::test_prompt_editor_llm_improvement_stream_and_apply`):
  оба требуют живой LLM-бэкенд (503), к правкам этой сессии отношения не имеют.
- Команда прогона:
  `COMFYUI_PATH=H:/ComfyUI-Easy-Install/ComfyUI ../../../python_embeded/python.exe -m pytest tests/ -q`
- ComfyUI: `http://127.0.0.1:8188`, запускается
  `python_embeded\python.exe ComfyUI\main.py --use-ck-attention --cuda-device 1 --port 8188 --disable-pinned-memory`
  (лог: `H:/ComfyUI-Easy-Install/comfyui_h3zs2.log`). После правок Python-модулей ComfyUI
  обязательно перезапускать.

## Сделано в этой сессии

1. **Шум продолжения — одно поле на весь ролик** (пункт 3 старого плана).
   - `h3s_gen.position_noise(video, audio, seed, start)`: каждый латентный шаг рисует свой блок
     от генератора с сидом `(сид, абсолютный пиксельный кадр шага, поток)`. Видео — по сетке
     17 кадров (5 латентных шагов), звук — по тикам 40 Гц. Индексация по абсолютному кадру
     (не `off_t + i`): у видео головной офсет сетки, у звука его нет.
   - `core.noise_seed_for(project, index, kind)`: поле принадлежит фильму — общий сид проекта;
     свой сид у отрезка («Ещё дубль», Seed Hunter) = своё поле, следующие отрезки цепочки его
     наследуют; отдельный `refine_seed` — тоже своё поле.
   - `core.seg_param`: сид сегмента больше не «сид проекта + № отрезка» (зеркало в
     `web/js/h3s_core.js`); ключ кэша сегмента получил абсолютную позицию (`"at"`);
     `core.KEY_VERSION` = 2 → старые кэши невалидны, всё пересчитается один раз.
   - Юнит-тесты в `tests/test_gen.py`: шум по абсолютному времени, одно поле через стык в
     реальном прогоне, правило сида поля.
2. **Пункт 5 старого плана**: в карточке отрезка предупреждение про перекрытие 39/56 кадров
   («просадка на склейке — 22 кадра измерены как лучший вариант»), + переводы en/th/zh.
3. `docs/h3-video-chunking-findings.md` — таблицы замеров (в прошлой сессии файл упоминался,
   но в репозитории его не было).

## Замеры реальной генерации (H3 ref2va int8, 5060 Ti)

A/B на обучающей длине: два клипа по 124 кадра, один промпт, перекрытие 22, 640×352, 10 шагов,
сид 4242. Отличие только одно: второй клип делит поле фильма или имеет свой сид 4243.
Первый клип в обоих прогонах побитово идентичен (max |diff| = 0.0) — сравнение изолировано.

| | общее поле | своё поле |
|---|---|---|
| DC-шаг на стыке (латент) | +0.0169 | +0.0299 |
| … доля от типичного шага внутри клипа | 0.41× | 0.69× |
| дрейф к клипу 1: яркость / контраст / детали | +0.025 / ×1.068 / ×1.04 | −0.101 / ×0.692 / ×0.737 |
| рейтинг шва Lab (скачок люмы / типичный) | ×3.65 | ×2.79 |

Общее поле вдвое уменьшает DC-шаг на стыке и держит тон второго клипа (контраст 7 % вместо
31 % разницы). Рейтинг шва Lab — статистика одного кадра, реагирует в основном на смену
контента между промптами; читать его вместе с дрейфом.

## Следующие шаги, по порядку

1. **Закоммитить** изменения этой сессии (в рабочем дереве они не закоммичены).
2. **Пункт 2 старого плана — свап на реальной склейке**: два шота с режущим переходом, точка на
   персонаже в первом кадре. Если на втором шоте маска уедет — задать явный якорь
   (`mask_config["shots"]`: `{"frame": N, "point": [x, y], "box": [...]}`).
3. **Пункт 4 старого плана — видеорампа перехода** (smootherstep, 4–8 кадров): только после живого
   рендера, который подтвердит полярность `noise_mask` в `sample_segment`
   (`w_v[:ov_t] = 1.0` для замороженного префикса читается неоднозначно).
4. Подумать про отдельный переключатель «шум по кадрам фильма / своё поле у отрезка»
   (сейчас поведение выбирается наличием своего сида у отрезка).

## Свап на реальном резе — проверено

`docs/swap-mask-shot-cuts.md` (кадры в `docs/screenshots/swap_cut_*.jpg`): живое видео
608×1056, рез на кадре 138, точка на лице в первом шоте, 170 кадров через
`h3s_swap_mask.prepare`.

- на резе маска **пересаживается** на человека нового шота (площадь 0.259 → 0.513 за один
  кадр), а не тащит старый силуэт на толпу;
- пустых кадров 0 из 170, слайда на фон нет (137 / 138 / 145 / 160 — на глазах);
- авто-путь пересаживается только если на новом шоте ровно один человек; иначе шот
  остаётся нетронутым, а выбрать человека можно явным якорем (покрыто
  `tests/test_swap_sam3.py`).

**Полярность `noise_mask` для рампы — выяснена**: `w_*` — вес замка (1 = берём готовый
латент), сэмплеру отдаётся `noise_mask = 1 − w_*`, значит 0 = держать латент, 1 = свободно.
Независимое подтверждение — звук перекрытия выходит sample-exact (`kept sound,
sample-exact splice … corr 1.0`) при `w_a = 1`. Видеорампа = понижать `w_v` на первых
кадрах перекрытия (1 → 0), знак менять не нужно.

## Тестовое видео переходов с человеком

`output/h3labstudio/person-transitions/full_b7b1a23d72c6fc83.mp4` — 3 отрезка по 124 кадра,
768×448, 10 шагов, сид 777, общее поле шума, перекрытие 22, длина выхода 328 кадров (13.7 с).
Женщина в красном пальто на дощатом настиле у реки, камера сначала наезжает, потом облетает
её справа, потом ближе к профилю.

- стыки: рейтинг Lab 1.31 («лёгкий скачок» / soft), скачок люмы −0.92 и −0.89 из 255 при
  типичном шаге 0.16–0.18 между соседними кадрами — меньше 1 % яркости, на глаз не видно;
- человек, пальто и тон совпадают по обе стороны обоих стыков (контактный лист
  `scratch/person_sheet.jpg`, кадры 118/123/124 и 225/226/232);
- перепад кадра на первом стыке даёт **задуманный** облёт камеры из промпта, а не артефакт.

**Важно для A/B**: `level_lock` включён по умолчанию (`core.level_lock_frames`, окно 12 кадров)
и решает стык на порядок лучше, чем без него. Та же цепочка из 4 клипов: без level_lock
рейтинг шва ×5.09 (hard), с ним ×1.65 (soft). В моих первых тестовых JSON он был выключен
руками — это была моя ошибка шаблона, а не поведение пака.

### A/B режимов продолжения на том же сценарии (protected vs h3studio)

Тот же человек, тот же сид, всё остальное идентично. `h3studio` режет стык заметно лучше:

| | protected | h3studio |
|---|---|---|
| шаг люмы, стык 1 (из 255) | −0.92 (×5.1 от типичного шага) | **−0.11 (×0.8)** |
| шаг люмы, стык 2 | −0.89 (×5.4) | **+0.43 (×1.1)** |
| клип 3 против клипа 1: яркость | −0.059 | **−0.025** |
| … контраст | ×0.958 | **×0.980** |

Поэтому `continuation_method` по умолчанию теперь **h3studio** (`h3s_core` + зеркало JS),
стыки в UI переставлены (Studio первый) и под ними добавлена пояснительная строка; старые
проекты сохраняют свой режим. Видео h3studio: `output/h3labstudio/person-transitions-h3studio/`.

## Режимы генерации: проверены и объединены

Один и тот же клип (124 кадра, 640×352, сид 4242, 10 шагов), замеры по итоговому MP4:

| режим | время | резкость (Laplacian) | средний градиент | detail пака |
|---|---|---|---|---|
| 1 этап | **224 с** | **119.6** | **19.77** | **0.0349** |
| 2 этапа (сток, абсолютная σ) | 258 с | 30.6 | 8.14 | 0.0207 |
| Независимые 2 прохода (BasicScheduler) | 284.5 с | 17.8 | 7.95 | 0.0204 |
| Low Res → High Res (luna) | 237.5 с | 75.4 | 9.88 | 0.0239 |

Выводы:
- на одном и том же размере **«1 этап» и резче, и быстрее** — двухпроходные режимы мылят
  (черновик в половинном размере + апскейл не возвращают высокочастотную детализацию);
  их смысл — получить **больший** конечный кадр, а не больше деталей в том же размере;
- «Независимые 2 прохода» — вариант «2 этапов» (тот же пайплайн, отличается только
  BasicScheduler + свой сэмплер во втором проходе) и по всем метрикам слабейший → **объединён**
  с «2 этапа · сток» в один режим «2 этапа», разница переехала в переключатель
  «BasicScheduler + свой сэмплер» (в блоке «HiRes · Проход 2»);
- «Low Res → High Res» (luna) — отдельная вещь (один запуск, обученный латентный апскейлер,
  свой сплит шагов) и лучший из двухпроходных → оставлен отдельным;
- «π pi-H3 · DWD» — эксперимент, уже слит в один пункт с переключателем 2/4 шага и выбором
  адаптера.

Итог в UI: **1 этап · 2 этапа · Low Res → High Res · π pi-H3 · DWD** (4 пункта вместо 6).

## Настройки: чистка и новые кнопки

- **«Генерация»**: pi-H3 больше не две вкладки — один режим «π pi-H3 · DWD», внутри
  переключатель 2/4 шага и **выбор файла адаптера DWD из любой папки loras**. Адаптер привязан к
  числу шагов: отдельные `settings.piflow_lora2` и `settings.piflow_lora4` ("" = встроенное имя
  `pi_h3_<n>step_dwd_adapter_int8_convrot.safetensors`); старое одиночное `piflow_lora` мигрирует
  один раз в привязку того числа шагов, при котором его выбрали. Ключ кэша включает сам файл
  через `_piflow_env`, так что смена адаптера честно пересчитывает клип.
- **«Загрузка моделей»**: у каждой модели кнопка «📂» (показать файл или папку в проводнике)
  и «🗑» (удалить с диска, второй клик «Точно?»), в шапке — «📂 папка моделей». Новые
  маршруты `/h3lab/models/downloads/reveal|remove`. Проверено end-to-end: reveal вернул путь
  установленной VAE, remove удалил подложенный тестовый файл, статус вернулся в `missing`.

## Публикация

Репозиторий `https://github.com/fater11/H3ZeroStudio-ast` — **remote уже подключён**
(`git@github.com:fater11/H3ZeroStudio-ast.git`), все коммиты этой и предыдущих сессий запушены в `main`.
`gh` CLI на машине по-прежнему не установлен (для PR/issue понадобится либо он, либо API по токену).

Историческая справка (уже неактуально): изначально у локального репозитория remote не было.
Шаги, когда дойдём:
1. `git remote add origin https://github.com/fater11/H3ZeroStudio-ast.git`;
2. аутентификация: либо SSH-ключ (`git@github.com:fater11/H3ZeroStudio-ast.git`), либо HTTPS с
   personal access token — спросить у пользователя, что удобнее (без `gh` push иначе не пройдёт);
3. `git push -u origin main` — дерево чистое, HEAD `42b51dc`; в репозитории уже лежат
   `docs/promo.mp4` (6.8 МБ) и `docs/images/promo.gif` (12 МБ) — для GitHub нормально, но если
   репозиторий публичный и хочется лёгкий клон, их можно вынести в Releases.

## Пункты HANDOFF: свап и видеорампа — закрыты

**Свап на реальном резе** — `docs/swap-mask-shot-cuts.md`: обе ветки решения проверены на живых
кадрах (SAM 3.1, `prepare`, 280 кадров): рез 138 (один человек) → маска пересаживается на
человека нового шота (0.259 → 0.513 за кадр, пустых кадров нет); рез 224 (толпа) → авто-путь
**отказывается** (маска пуста до конца шота — случайного зрителя не подменяем), но с явным
якорем `{"frame": 224, "point": [...]}` маска садится ровно на указанного человека. Якорь надо
ставить на тело: точка на красном галстуке сегментирует галстук.

**Видеорампа перехода** — реализована (`h3s_gen.video_lock_weights`, настройка
`video_ramp_frames`, в ключе кэша как `vramp`), но **замер показал, что эффекта нет**: на том
же сценарии с человеком (3 клипа, 124 кадра, h3studio, сид 777) рампа 12 px против 0 меняет
все числа в пределах шума (±0.005), а стыки и без неё мягкие (0.1–0.6 от типичного шага между
кадрами). Полярность `noise_mask` подтверждена: `mask = 1 − w`, 0 = держать (звук перекрытия
выходит sample-exact). Рампа остаётся **экспериментом с выключенным по умолчанию** значением —
смысла ставить её дефолтом нет.

## Сверка с эталонным воркфлоу свопа (minimax_h3_character_swap_workflow_v1.1)

Разобран чужой воркфлоу (BFSNodes + Minimax). Наш путь совпадает с ним по существу: та же
модель (ref2va pruned + 8-step turbo), **тот же swap-LoRA** `minimax_h3_character_swap_v1.1_ref2va_fro`,
гид = кадры источника, референс = `<Picture 1>`, 8 шагов / euler / cfg 1 / shift 12–3. Взяли то, чего
не было:

- **`body_swap:` бриф** вместо строчки-ссылки на референс (структура `subject_definitions /
  summary / detailed_description`, включая «prevent identity drift, texture crawling and flicker»);
  `{details}` подставляется из поля «Внешность» карточки персонажа;
- **промпт второго прохода** (`settings.refine_prompt`, пусто = промпт отрезка): второй проход может
  добивать детали, а не переописывать сцену; входит в ключ кэша;
- **форма маски замены** (`swap_expand` 16 px, `swap_feather` 12 px, `swap_fill_holes`,
  `swap_temporal_expand` 2 кадра) — их значения из проверенного воркфлоу; тоже в ключе кэша;
- ранее взято: автоточка/маска (клик + рамка в SAM, вето на фрагмент по YOLO-персоне), зерно и
  пресет кодировщика в экспорте.

Не взято (осознанно): их планировщик шотов с покадровыми промптами/референсами — это отдельная
большая фича (у нас таймлайн + кэш + level_lock/Studio закрывают то же на уровне отрезков);
color-swap LoRA `…multiple_by_color…` — только для фото, к видео не прикладывается; Molmo2 —
подключается как **текстовый энкодер H3**, а не как помощник, так что это не drop-in.

## Сессия 29–30 ноября 2026: «Серия» (клип по песне), ошибка «259», скорость промтов

Состояние репозитория: remote `git@github.com:fater11/H3ZeroStudio-ast.git` уже подключён, ветка `main`, всё ниже запушено.

### Исправления и их причины (коммиты, от новых к старым)

| Коммит | Причина и суть |
|---|---|
| `0935b05` | **Почему «Серия» так долго пишется** и почему часто мелькал «Повтор отрезка N…»: запись промтов шла параллельно (3 сразу), а комбо OmniRoute не держит одновременные запросы — 3 запроса отвечали за 0.4–0.5 с вместо 20 с, сервер уходил в шаблон, клиент это видел как срыв и повторял. Вернул строго последовательную запись. |
| `9b4a6d9` | Отменено предыдущим: тот самый параллельный вариант. Оставлен как история решения — не возвращать, пока в комбо нет поддержки параллельных запросов. |
| `98d10c2` | Один повтор отрезка через 4 с перед откатом на шаблон; статус пишется текстом в уже существующие строки — панель больше не перестраивается на каждом отрезке (иначе нельзя ни печатать, ни тянуть размеры). |
| `a8be4e8` | **Корень «ошибки 259»**: `h3s_song_split.choose_blocks` строил штрафы за стык для `range(1, total_blocks)`, а перебор доходит до `pos == total_blocks` → `KeyError(259)`, и Python печатает такой ключ как голое число `259`. Исправлено диапазоном `+1`; `KeyError` в HTTP-слое теперь отдаётся текстом «внутренняя ошибка ключа …». |
| `9f37ce5` | Ошибка плана показывается прямо в панели «Отрезки и промты». |
| `d0dc0ac` | Недоступный ComfyUI объясняет себя: «ComfyUI не отвечает — дождитесь запуска сервера и повторите» вместо числа в углу панели. |
| `b31f3ba` | Ручные отрезки после плана: `＋ стык` делит отрезок пополам, `✕ стык` сливает; число отрезков едет вместе с границами (`st.beats = list.length + 1`), иначе сервер отказывает «количество ручных границ не соответствует числу сегментов». |
| `7097bc4` | Обновляется только прогресс Whisper, состояние «Серии» живёт между вкладками, распознавание не перезапускается, после Whisper интерфейс возвращается в рабочее состояние, ошибки отрисовки не убивают панель. |
| `4fde7f9` | Ручные размеры textarea переживают перерисовку, прогресс обновляется на месте. |
| `5eba079`, `4dc4af3` | «Подставить время в текст» всегда нажимаема (при отсутствии слов сначала распознавание), результат пишется под кнопкой и не теряется. |
| `e5a8357` | Время Whisper подставляется в лирику; правки стыков принимают запятую и сообщают о каждой ошибке. |

### Проверено

- `plan_song(183.408 с, 960×544, 16 отрезков, 456 слов)` → ок, 16 отрезков (после `a8be4e8`); до фикса 16 отрезков с словами давали 400 с текстом `259`.
- `POST /h3lab/series/write` с `only=0`, `allow_fallback=false` → готовый промт за **19.8 с** (модель работает).
- Три параллельных `/h3lab/series/write` → по 0.4–0.5 с (мгновенный отказ комбо) — это и было причиной шторма повторов.
- `pytest -q tests/test_static.py tests/test_series_state.py` — зелёные на последнем коммите.

### Ограничения, которые надо помнить

- Запись промтов последовательная: ~20 с на отрезок, 16 отрезков ≈ 5 минут. Ускорить без срывов можно только снижением `max_tokens` на отрезок (16k → ~6k) или записью по 2 отрезка за запрос (риск обрезать JSON).
- Правки Python требуют перезапуска ComfyUI, правки `web/js` — `Ctrl+F5`.
- Сервер не пишет наши ошибки серии в `user/comfyui_8188.log`; диагностика — по телам ответов маршрутов.

### Находка: `comfyui-deno-custom-nodes`

`H:\ComfyUI-Easy-Install\ComfyUI\custom_nodes\comfyui-deno-custom-nodes` (Deno2026, v0.7.133, GPL-3.0, ~29 нод, 50 тестов). Прямо по теме Lab:

- `(Deno) MiniMax H3 Acc LoRA Loader` грузит официальные Alibaba PDD-адаптеры: LoRA + **32 time-dependent PDD output heads**, фьюз по фактическим границам сигм; рекомендация `simple/euler`, 8 шагов (4–12 работает), shift 12.0/3.0, сила LoRA 1.0. Для curve-pruned модели подтягивает полный чекпойнт и переносит AdaLN-апдейты, иначе compatibility-режим с предупреждением.
- В `models/minimax_h3_acc_loras/` уже лежат `pi_h3_2step_dwd_adapter_int8_convrot.safetensors` и `pi_h3_4step_dwd_adapter_int8_convrot.safetensors` — это и есть «pi N шагов»; DENO применяет их по сигмам, а не подменой модели на турбо.
- `(Deno) MiniMax H3 Tiled Sampler` — финальные 1–3 шага в тайлах (896×704, overlap ≥256×320): все тайлы читают один кадр, блендинг косинусом, апдейт общий; 16 ГБ хватает (15 с 1920×1088 = 6 тайлов, один шаг ≈520 с).
- Пак ещё не проверен в живом сервере; требует ComfyUI ≥0.30 с native H3.

### Задача, которую владелец просил и которая НЕ сделана

Тесты в ноде на видео с переходами 4–5 сегментов, человек по референсу `output/h3_sheet_00016.png`, генерация `pi 4 шага`; сравнить режимы продления и найти причину «пережигания» картинки; модели: `10Eros_Max_8stepTurbo_v1.0_hybrid-int8_HQ`, `dasiwa_minimax_h3_ref2va_v5xs_pruned_graviton_int8_row-wise_convrot_runtime_mixed`, `minimax_h3_ref2va_pruned_int8_convrot.safetensors`. Если виновата турбо-модель — прогон 1 этап, 8 шагов, `LCM/simple`, 8–12 шагов с VSA sparsity 10 % или SLA 13 % на всех блоках, старт 0.2. Правило работы: сначала пилот на одном сегменте, результат владелец сравнивает глазами, массовый запуск — только после его «да».

## Источники

- `docs/h3-video-chunking-findings.md` — таблицы замеров этой сессии.
- `ComfyUI-Minimax-H3-Continuation`, `docs/LEARNINGS.md` — native latent-tail guide, жёсткий splice даёт вспышки,
  шумовые рампы перехода, низкошумовой refine окна перед append.
- Comfy docs: MiniMax H3 Multiframe (Add Guide, `<Picture N>` и таймлайн-анкоры).

## 2026-12-01 — DENO v0.7.133, актуальное задание для второго агента

Источник: ../comfyui-deno-custom-nodes, HEAD 87d9117. Оба проекта GPL-3.0. Предпочтительна опциональная интеграция через зарегистрированные ноды, при переносе сохранить лицензию/авторство. Не изменять DENO. Сохранить прежние секции HANDOFF и незакоммиченные правки. На момент записи DENO-интеграция еще не реализована.

### Обязательные ограничения пользователя
- PDD и Acc LoRA исключены: используем вмерженный Turbo либо pi4. Не добавлять второй ускоритель.
- RTX Video Finisher, RTX VFX и VSR исключены.
- Только Ref2VA. DaSiWa исключена из новой матрицы. Faster Whisper CPU оставить, не устанавливать OpenAI Whisper.
- Не менять рабочие пресеты и исходные проекты, не переписывать промты при перестановке референсов. Проверять /queue перед генерацией и рестартом. Отдельные тестовые project IDs.

### P0: Tiled High Res
- В h3s_gen.py sample_segment ветка luna уже рассчитывает low_s/high_s, trained_lifter, memsave, callbacks, phase_times. Найти фактический luna_two_pass по импорту.
- DenoMiniMaxH3TiledSampler.sample(model, positive, latent, sigmas, seed, tile_width, tile_height, overlap_x, overlap_y): consensus Euler, CFG=1, общий глобальный шаг, cosine overlap. Проверить NodeOutput/with_report. Не подменять тихо пользовательский sampler.
- Вход DENO — чистый upscaled latent, DENO сам добавляет шум. Получить корректный x0, learned lift в VAE space, отдельное re-noise к high_s[0], расписание до 0. Не подавать уже зашумленный high-state. Аудио должно быть чистым финальным, не промежуточным sigma-state. Сравнить обычный clean-refine baseline с тем же x0 и sigma.
- v0.7.133 поддерживает video noise mask (1 redraw, 0 keep), audio mask должна быть 0. Сохранить locked overlap Extend. Regional conditioning/ControlNet и core BlockSparseAttention не поддерживаются. Keyframes переключают retained session на отдельные native sessions. VEDA проверять A/B, не гарантировать поддержку. pi4/DWD проверять отдельно по latent format, scheduler, decode; при несовместимости блокировать комбинацию с понятным сообщением, не менять рабочий pi4.
- OFF по умолчанию, отдельный режим full/tiled, tile_w/h, overlap_x/y, audio preservation. Нормализация Python/JS, SETTINGS_KEYS, presets, takes, cache signatures (OFF не меняет старые ключи). Проверить tile_layout и кратность; стартовое предложение 768x768 overlap 128. UI: grid/model calls/peak VRAM/wall time/audio_equal, ETA по тайлам. Не выгружать модель каждый тайл.

### P1: звук и память
- В Stage 2 refine уже восстанавливается исходный draft audio точным тензором. В luna другая sigma boundary. Сохранять чистый финальный audio первого прохода, проверять shape/torch.equal/hash. Для tiled pass-through обязателен. Cut/Extend, frozen overlap, resume, отдельные голоса, экспорт; song track не менять.
- Целевая выгрузка CLIP: deno_text_encoder_unload.py и _unload_clip_patcher в deno_audio_analysis_finalize.py. Сначала проверить существующий h3s_memory.py и h3s_models.py (unload_model_and_clones, cleanup_runtime). Opt-in после всех pos/neg encode, перед sampling, только CLIP patcher; не diffusion/VAE. Если load_device == offload_device на GPU, предупредить. Измерить peak VRAM, encode/load time следующих сегментов, conditioning cache, Resume.
- Защита нумерации аудио: существующие refs_manual_order, voice_bindings (до 3 standalone), core.audio_refs, h3s_gen.ref_audio_latents, JS parity. При отсутствии любого файла в используемых слотах не сдвигать номера, включая card audio и смешанные источники. Проверить disabled/skipped, лимиты, input audio, card labels, отсутствие VAE. Не переписывать исходный prompt. Не смешивать voice slots и дорожку таймлайна.

### P1: аудиоанализ писателя
- Изучить deno_audio_transcript.py, deno_audio_analysis_finalize.py, docs/workflows/minimax-h3-r2v-audio-reference.json. Оставить Faster Whisper CPU, h3s_song_split.py/h3s_vocal.py/h3s_whisper_audio.py (PyAV19 fix).
- Использовать words/BPM/beat positions/activity/lyric sections; компактное описание tempo, energy/rhythm по отрезкам, vocal presence, pauses, уверенность разделов. Unknown при недостатке данных. Не выдумывать инструменты/эмоции/припевы по timestamps. Не отправлять исходное аудио внешнему LLM без отдельного согласия.
- Кэш audio content/model/options/version; контекст директору и писателю, не менять сетку, таймкоды и слова. Тесты русской речи/музыки, неизвестных границ, отсутствие слов.

### P2: Film Grain при экспорте
- deno_film_grain.py: CPU amount/size/roughness/tone weighting/temporal_mode/seed/frame_offset/grain_scale_mode. OFF по умолчанию, диалог Save Video + параметры. Потоковые порции с абсолютным frame_offset, одинаковый результат при другой длине чанка и на стыках. Сохранять цветовой диапазон, длительность/аудио, не модифицировать latent/takes/previews.
- Хэш финального export recipe учитывает grain; inference cache неизменен. h3s_stream_export.py write_frames/_export_clip/studio export cache; обычный и streaming export, не применять дважды. RTX Finisher НЕ добавлять.

### GPU матрица: три подтвержденные локальные модели
Пути относительно models/diffusion_models:
- video/H3/minimax_h3_hybrid_Turbo V3.0_RefGate_Pruned_INT8.safetensors
- video/H3/RefGate_Pruned_INT8_convrot.safetensors
- video/H3/10Eros_Max_8stepTurbo_v1.0_ref2va_orthfix_int8.safetensors
Проверить метаданные/контракт Ref2VA, тип квантования, прунинг, VEDA bf16. Не выводить совместимость только из имени. Одинаковые ref, seed, 6–10 s, русская речь + движение + видимый текст; 24 fps, размеры на сетке H3. Внутри пары одинаковые условия; фактические sigmas фиксировать.
A: обычный Low/High 4+4, 1 MP.
B: Low 4 + Tiled 4, 1 MP.
C: Low 4 + Tiled 4, 2 MP.
D: Low 8 + Tiled 3, 2 MP.
E: обычный clean-refine с тем же x0/high sigmas (изолировать тайлинг).
F: pi4 baseline 1 MP, только совместимая pruned модель.
G: pi4+tiled 1 MP, далее 2 MP только после доказанной совместимости. Не накладывать pi4 на Turbo без подтверждения совместимости.
Сначала A/B на всех трех (6 прогонов); затем C–E на прошедших моделях, F/G только при совместимости. Сравнить wall/phase time, peak allocated/reserved, nvidia-smi, model load count, лицо/текст/движение/границы тайлов, audio_equal, lip sync, locked overlap. При OOM сохранить отчет, отдельно снизить tile size. Сначала unit tests, затем реальные GPU A/B. CPU mocks не доказательство визуального качества. На проверке после переподключения очередь 0/0; RTX3090 и RTX5060Ti обнаружены, проверить устройство фактического ComfyUI перед запуском.

### Старые незакрытые задачи
- Проверить dev/experiments/series_writer_project_bench_result.json (26 отрезков, Hermes/HY4 Flash/MiniMax M3.1 Flash), final_regression_status.log, compat_regression_status.log; не дублировать живой процесс.
- GPU Resume и полный клип: dev/experiments/series_gpu_resume_bench.py, не трогать активную очередь. CPU чтение checkpoint №20 0.1861 с против 2.0256 с весь префикс; не GPU замер.
- Чистая аудиоподсистема: Python 3.12 + Faster Whisper 1.2.1 / CTranslate2 4.9.1 / PyAV19.0.2: 9 слов распознано за 10.12 с с загрузкой после исправления. Полная чистая установка ComfyUI на другой машине не проверена.
- Профильные tests luna/gen/core parity/voice/stream export/series/static + Node UI harnesses, tools/tests_badge.py --write, затем полная регрессия pytest tests. git -c core.whitespace=cr-at-eol diff --check. Фиксировать реальные результаты и ограничения в HANDOFF.

## 2026-12-01 — DENO: код реализован, передача GPU-тестов второму агенту

Эта запись заменяет статус "не реализовано" в предыдущих секциях DENO. PDD / Acc LoRA / RTX Video Finisher не добавлялись. DaSiWa в новых тестах не использовать. Выбранные три checkpoint-файла существуют на диске (video/H3/minimax_h3_hybrid_Turbo V3.0_RefGate_Pruned_INT8.safetensors, video/H3/RefGate_Pruned_INT8_convrot.safetensors, video/H3/10Eros_Max_8stepTurbo_v1.0_ref2va_orthfix_int8.safetensors).

### Изменения, фактически записанные на диск
- h3s_luna/luna_two_pass.py, h3s_gen.py: high_mode split (старый алгоритм), clean (обычный sampler после полного Low до sigma 0, чистое аудио сохранено), tiled (DenoMiniMaxH3TiledSampler.sample, чистый lifted latent, audio mask 0, video mask, проверка shapes, dtype и torch.equal аудио). Для clean/tiled отдельные законченные Low/High schedules. High denoise пока использует прежний расчет arm_sigmas для сравнения Clean и Tiled. Нельзя считать Split и Clean одинаковой траекторией.
- h3s_core.py, web/js/h3s_core.js, web/js/h3s_settings.js: настройки, нормализация, generation presets и cache signatures. OFF/split по умолчанию. Tiled defaults 896x704, overlap 256x320; Euler/CFG=1, без внешнего SAMPLER/SIGMAS, pi-H3 DWD пока запрещен в Clean/Tiled. Не обходить защиту, пока не подтверждены VAE/latent/scheduler. Обычный pi4 не изменен.
- Opt-in unload_text_encoder после pos/neg conditioning в sample_segment через существующий h3s_memory.unload_patchers; пропуск, если load и offload равны CUDA. Не меняет inference cache.
- h3s_gen.ref_audio_latents и h3s_chars.card_parts: не сдвигать standalone audio slots при именованном/множественном/явном референсе или наличии карточек с голосом; несовпадение audio в snapshot карточки и фактическом содержимом — понятная ошибка. Исходный промпт не переписывается.
- h3s_vocal.py: VERSION 7, измеренные RMS окна относительно пика RMS трека, вместе с существующим BPM/beat positions. h3s_series.py: объединение известных word/activity intervals, vocal evidence и происхождение секции, относительный уровень RMS в writer/director context. Не распознает настроение/инструменты, отсутствие детекции не означает тишину; Faster Whisper CPU оставлен.
- h3s_grain.py, h3s_stream_export.py, h3s_gen.py, h3s_core.py, web/js/h3s_core.js, web/js/h3s_menus.js, web/js/h3s_editor.js: Film Grain (DENO CPU), transient export_film_grain, параметры amount/size/roughness/tone/seed/pattern/scale, default off. Streaming: после композитинга, global frame offset, bypass smart stream-copy. Classic: bounded CPU chunks, не применять поверх legacy grain. Отдельная сигнатура финального MP4, не latent/take cache. Сохранение отдельного клипа с grain идет через готовый префикс.
- Резервные копии исходников: dev/backups/deno_refine_20261201_092736_813248 и dev/backups/deno_audio_export_20261201_093100_674405. Не откатывать чужие незакоммиченные правки. Синтаксис Python/JS и diff --check прошли.

### Уже выполненные проверки
- Предыдущая полная регрессия до DENO: 904 passed, 11 skipped. Новый DENO профиль: 204 passed, 1 skipped, 5 warnings (dev/experiments/deno_regression_status.log).
- tests/test_deno_integration.py: CPU mocks двух проходов, audio equality/locked prefix, cache separation, grain chunk offsets, music evidence. Добавлены отдельные тесты настоящего DENO grain + CPU MP4 export и JS/Python parity.
- Старый тест test_targeted_save_ui.mjs ожидал сброс refine_identity_images при переключении в 2-stage. Сравнение с backup подтвердило, что production applyGenerationMode не изменялся и намеренно сохраняет этот выбор. Исправлено устаревшее ожидание теста, повторный Node harness: PASS.
- Дополнительная регрессия экспорта: dev/experiments/deno_export_regression.log, проверить последний итог (на момент записи запущена). Не дублировать живой pytest.
- Реальные GPU прогоны новых режимов НЕ проводились. VEDA/ConvRot/DENO и pi4 не считаются совместимыми до фактической проверки. Состояние очереди проверить заново.

### Задания второму агенту
1. Сначала проверить актуальное дерево и результаты дополнительной регрессии. Перезапустить ComfyUI только при пустой очереди, открыть UI Ctrl+F5, убедиться, что зарегистрированы DenoMiniMaxH3TiledSampler и DenoFilmGrain. В Settings/Generation/Low Res → High Res проверить High Res mode и параметры тайлов; проверить диалог Save Video и отсутствие зерна на исходных клипах. Никаких новых PDD/RTX.
2. Реальная GPU матрица: три вышеуказанные модели; Ref2VA, фиксированные seed, одни refs/prompt, русский голос, движение, текст в кадре, 6-10 секунд, VEDA bf16. Установить actual compute GPU из system_stats, не менять рабочие пресеты. Для каждой модели A=Split 4+4 1 MP, B=Clean 4+4 1 MP, C=Tiled 4+4 1 MP (та же Low schedule и High sigma, что B). Затем Clean/Tiled 4+4 2 MP и 8+3 2 MP только если начальная матрица проходит. Сохранить фактические sigmas, denoise, seed, resolution, tiles, overlaps, phase time, wall time, peak VRAM, DENO model_calls, audio_equal/hash. Сравнить B/C именно для влияния тайлинга. 4+4 и 8+3 это total steps 8 и 11 + соответствующий lowhigh_low_steps.
3. DENO sampler вызывает собственную синхронную Euler процедуру и печатает tile progress; обычный H3 high-stage callback не вызывается. Уточнить отображение прогресса/ETA и cancel на реальной генерации, при необходимости адаптировать UI (не изменять DENO). Проверить отдельные Cut/Extend, frozen video/audio mask, Resume, входные voice refs, неповрежденный latent и lip-sync.
4. pi4 проверять отдельно только на доказанно совместимом pruned checkpoint, не складывать с вмерженным Turbo без подтверждения. Код сейчас намеренно запрещает Clean/Tiled с DWD; обычный pi4 baseline доступен. Для снятия ограничения нужна отдельная проверка контракта, а не формальное отключение guard.
5. Text encoder unload OFF/ON A/B: peak VRAM, encode/load time на следующих сегментах, cache hit, отсутствие выгрузки diffusion/VAE. Film Grain: same seed/chunk sizes, streaming/classic, save prefix/range, duration/PCM audio integrity, old full MP4 not reused when grain differs. Аудио: карточки, 2/3 голоса, смешанные refs, missing slots. Проверка writer energy на реальной русской песне.
6. После выполнения записать результаты/ошибки в HANDOFF, повторить полную pytest регрессию + Node harnesses. Не выдавать CPU mocks за GPU качество.

## 2026-12-01 — Motion Context: реализация и передача GPU-проверок

Источник идей: https://github.com/NikoDemon80/ComfyUI-H3-Motion-Context (GPL-3.0). Использованы собственные реализации для AV checkpoint/timeline H3ZeroStudio; исходники ComfyUI и DENO не изменены. Geiru/Masked Hold — идеи Roycho, цепочка upscale также опирается на работы UltimateUpscale. Старые секции HANDOFF сохранить.

### Фактически записано
- h3s_motion.py: extra_item/trim_av/validate_tail_budget, exact_video_prefix, context_prefix/decode_context, tiled_refine (DENO) и sparse_hold (опциональная зарегистрированная MiniMaxH3SparseHold).
- h3s_core.py + web/js/h3s_core.js: новые opt-in motion_drop, motion_masked_hold, motion_decode_context (0/1/2 полных цикла), motion_sparse_after (0 off), motion_disk_decode, chain_tiled, motion_tile_vram (0/manual, 16/24/32). Нормализация и cache signatures. OFF сохраняет старые ключи. Для decode-режимов ключи намеренно изолированы от старого RGB master (пока также инвалидируют AV cache).
- h3s_gen.py: wrapper sample_segment добавляет 17 кадров только перед настоящим Extend с overlap, без source/freeze/FLF. Доставляемый timeline не меняется. AV trim после семплинга, до VAE decode (это адаптация, а не идентичное воспроизведение upstream Trim). Проверка 362 trained max и расчетного токен-бюджета. pi-H3/DWD/ControlNet/Swap/footage не валидированы. Не обходить guard. Проверить качество после обрезки VAE, совпадение аудио и длительности; если нужна точная upstream реализация, отдельно хранить сырой AV хвост/декодировать до trim, не ломая timeline.
- Masked Hold: нативная video denoise mask, не дублировать video keyframe, точное восстановление целиком замороженного prefix; аудиоконтекст сохраняется. Проверить native model clean timestep и отсутствие лишних cond tokens на GPU. По умолчанию прежний LockWrapper.
- Chain High Res: существующий режим draft/refine имеет независимые ключи, get_draft, previous high-res latent и checkpoint resume. Добавлен Chain Tiled Refine именно для второго прохода из готовых черновиков. DENO Euler/CFG=1, внутренние sigmas, lock_overlap=true, freeze исходного audio. Не применять одновременно Sparse Hold, pi4, внешние samplers/SIGMAS. DENO использует собственный генератор шума, а не upstream shared chain noise; точное перекрытие держится маской. Не заявлять совпадение траекторий с оригинальным Chain Upscale.
- VAE pre-roll: целые 5 latent steps/17 px frames до начала перекрытия из предыдущего AV checkpoint; crop прогрева, проверка количества кадров. Обычный decode path, не DWD и не custom upscale decoder. Для недостаточного/несовместимого контекста обычный decode.
- h3s_motion_disk.py: disk-backed float32 frames.npy, checksum латента/контекста, atomic decode.json, временные chunks 5k+2, история перед чанком, отбрасывание 5px повторного начала. Возобновление с первого незавершенного чанка, copy-on-write после чтения. Не менять source latents/audio. Пока используется дополнительный дисковый кэш под cache/motion_decode; контроль свободного места есть, автоматическая очистка и реальный пик RAM требуют проверки. Не обещать битовое равенство с full VAE decode.
- h3s_seams.py: motion_probe (luma_step, frame-difference before/after, static_fraction, RGB overlap MAE), audio_overlap_probe (корреляция, лаг +/-30 ms, перепад уровня по untrimmed audio). Подключены к существующему seam report при сборке, не меняют кадры и звук. Не face identity/optical flow. Сохранить метрики до/после цветокоррекции.
- h3s_series.py: carried context duration, прежний framing/velocity/hand/pose/camera, естественные микродвижения, новые события после carry, запрет вокала/сюжетных обязательств в скрытом хвосте, не нарушать защиту вокальных стыков. Существующие промты не переписаны.
- web/js/h3s_settings.js: настройки Continuation/Seams и Stage 2, ручные размеры либо heuristic 16 GB 640x640 overlap192/192, 24 GB 896x704 overlap256/320, 32 GB 1024x896 overlap256/256. Auto GPU читает /system_stats и сохраняет выбранный класс в проект; это total-VRAM heuristic, не гарантия fit по текущей свободной памяти. На проверке active GPU RTX3090 24GB.
- Sparse Hold требует установку ComfyUI-H3-Motion-Context; pack на момент аудита не установлен. Обертка проверяет наличие MiniMaxH3SparseHold, поддерживаемый native SOL-attn/SLA; VEDA/VSA не подтверждены. Не принудительно патчить VEDA. Не добавлять PDD/RTX.
- Backups: dev/backups/motion_context_20261201_122949_050746, dev/backups/motion_disk_sparse_20261201_123411_017099. Не откатывать чужие незакоммиченные правки.

### Проверки
- dev/experiments/motion_context_focused.log: 18 passed, 5 warnings. CPU contracts for tail length, exact prefix, warm VAE, resumable disk decode and copy-on-write, optional sparse API, audio probe, JS/Python settings and cache parity. После добавления Auto GPU и chain tiled fake test запущен расширенный прогон с OMP_NUM_THREADS=2/MKL_NUM_THREADS=2; результат в dev/experiments/motion_context_regression_final.log. Первый широкий прогон остановлен на 26% из-за чрезмерного CPU oversubscription (только собственный pytest PID 26628), не GPU. Известный test_experiments_live_outside_the_test_suite исключен из-за временного deno_high_matrix_status.json второго агента. Не удалять его.
- Реальные GPU/визуальные прогоны новых режимов не выполнены, mock tests не доказывают качество. Браузерная визуальная проверка тоже нужна.

### GPU матрица / приёмка
Три выбранных checkpoint: minimax_h3_hybrid_Turbo V3.0_RefGate_Pruned_INT8, RefGate_Pruned_INT8_convrot, 10Eros_Max_8stepTurbo_v1.0_ref2va_orthfix_int8. Ref2VA, фиксированные seed, 6-10s, VEDA bf16, речь + движение + текст; никаких PDD/RTX. Проверить queue перед каждым запуском/рестартом, отдельные project IDs.
1. Baseline 3 Extend clips vs Masked Hold; native SOL/SLA отдельная ветка Sparse Hold (24/48 dense-after) только при установленной ноде. VEDA A/B и pi4 проверять отдельно, не обходить guard.
2. Geiru off/on на 3-5 продолжениях, одинаковая доставляемая длина. Проверить AV latent 5k+2, 17k+5 px, аудио ticks, абсолютные таймкоды русской песни, budget warnings, Cut/freeze/last clip. Визуально сравнить лицо/фон, особенно конец после latent trim и начало после стыка.
3. Render all drafts 0.5 MP, затем ordinary refine vs Chain Tiled 1 MP, потом 2 MP. Одинаковые draft keys, high sigmas/seed, проверка torch.equal protected overlap + audio, cache hit на повторе и после stop/resume. DENO progress/ETA/cancel. Тест 16GB/24GB tile classes, peak allocated/reserved, time, seam grid, качество лица/текста.
4. VAE pre-roll off/17/34; сопоставить RGB overlap, яркость, motion probe; Disk Decode interrupted after first committed chunk, restart, exact frame/audio count, disk use/peak RAM, visual boundary versus whole decode. Включать только для native VAE. Если надо, добавить управление очисткой disk decode.
5. Audio overlap probe на сырой речи и песне, проверка известных сдвигов, сравнение level step/freeze. Writer на реальной серии: не повторять действие, естественные микродвижения, без сдвига таймкодов.
6. Проверить результаты регрессии, UI auto GPU, сохранение пресетов; после GPU тестов полный pytest tests + Node harnesses с лимитом потоков. Зафиксировать реальные результаты в HANDOFF.

### Обязательный первый этап — короткое A/B сравнение со стандартом (уточнение пользователя)

Этот этап имеет приоритет над длинными сериями и 2 MP из предыдущей матрицы. Цель: доказать, что новая функция улучшает качество и/или время относительно реально используемого стандартного решения H3ZeroStudio-Lab, а не только успешно запускается. Не включать все новшества одновременно.

**Фикстуры.** Сначала одна цепочка из 3 коротких отрезков по 124 кадра (5,167 с генерируемого материала каждый, 24 FPS), два Extend с перекрытием 22 кадра, итог 328 кадров (13,667 с). Одна героиня: Picture 1 — образ, Picture 2 — точное лицо. Отрезок 1: русская речь и поворот головы, читаемая вывеска; 2: активное движение и плавное сопровождение камерой, тот же реквизит; 3: продолжение движения с крупным планом лица и фразой. Второй короткий сценарий для подтверждения победителей: 3 x 124 кадра музыкального клипа с активным танцем, вокалом и движением через оба стыка; использовать один и тот же звуковой трек и защищенные вокальные интервалы. При невозможности уложить конкретную модель/разрешение в бюджет документировать причину, а не незаметно менять параметры. Если нужен независимый Cut, добавить отдельную проверку, не включать в время основной цепочки.

**Контроль условий.** Первый проход на основной Hybrid V3; затем повторить успешные варианты на RefGate ConvRot и 10Eros из списка выше. На каждой модели baseline соответствует ее реально используемому рабочему рецепту: одинаковые checkpoint, LoRA, VEDA bf16, VAE, seed, prompt, references, 1 MP target, sampler/scheduler, CFG, фактические sigmas, overlap, аудиотрек, экспорт и цветокоррекция. Для native one-pass / Low-High / HiRes refine иметь отдельный baseline; не сравнивать разные pipelines как эффект одной галочки. Перед тестом зафиксировать экспортированный JSON конфигурации и версии. Отдельные проектные ID/дубли, независимые кэши, не изменять исходный рабочий проект. Первый измеренный прогон после прогрева моделей с отсутствующими целевыми AV-кэшами; повторный warm-cache/Resume измерять отдельно. Для финалистов повторить на втором seed, чередуя порядок A/B. Не запускать одновременно другие GPU задачи.

| A (контроль) | B (изменить только указанное) | Критерий |
|---|---|---|
| Текущий стандартный Extend (Studio/обычный, зафиксировать какой), все motion опции OFF | Geiru +17 | Качество конца и обоих стыков, идентичность, добавочное время и VRAM, точная длина |
| Тот же Extend | Masked Hold ON | Сохранение префикса, движение, лицо, время семплирования |
| Native SOL/SLA без Sparse Hold | SOL/SLA + Sparse Hold 24, затем 48 | Плавность стыков против времени внимания; VEDA — отдельный референс, не подменять attention backend внутри пары |
| Обычный VAE decode | pre-roll 17, затем 34 кадра | Из тех же сохраненных AV латентов, включая предыдущий латент: яркость, мерцание, время decode |
| Обычный VAE decode | Disk Decode | Те же AV латенты, пик RAM/VRAM, время, дисковый расход, артефакты на внутренних границах чанков; отдельно interrupted/resume |
| Стандартный HiRes refine из готовых draft 0.5 MP | Chain Tiled Refine до 1 MP | Одинаковые draft latents, высокие sigmas, seed и итоговое разрешение; сравнить качество/скорость, звук и префикс; отметить отличия noise/conditioning |
| Ручной Tiled preset | Auto GPU tile preset | Только если фактические размеры отличаются; фиксировать размеры, VRAM, число тайлов и время |
| Текущий Split Low/High 4+4 | Clean 4+4 и Tiled 4+4 | Сохранить прежнюю DENO матрицу; отдельные A/B против Split и Tiled против Clean (одинаковая high schedule, если сравнение это позволяет) |

Для decode-only A/B НЕ регенерировать AV из-за изменившихся ключей: вызвать путь decode на одной и той же копии латентов, измерить отдельно от sampling. Проверить совпадение исходных hash. Никаких PDD/RTX; pi4 только отдельный совместимый baseline без обхода guard. Если Sparse Hold pack отсутствует — BLOCKED, а не фиктивный PASS. Если 1 MP baseline OOM, записать это; более низкое разрешение является отдельной парой, не подмена.

**Обязательные измерения на каждый отрезок и цепочку:** wall-clock до готового предпросмотра, conditioning/model load, sampling (Low/High отдельно), upscale, VAE decode, save/master, peak CUDA allocated/reserved, пиковая RAM, размер кэша, количество кадров и аудиосэмплов. Отдельно seconds/step и seconds/delivered second; считать разницу времени B относительно A (%), не смешивать холодный старт и кэш-хит. Warm resume: время загрузки checkpoint и число реально пересчитанных сегментов. Для тайлов — фактические размеры, calls и число шагов. Не включать время человеческой оценки в GPU время.

**Оценка качества:** сохранять исходные MP4 всех трех отрезков и склеенный ролик, одинаковые контактные листы из начала/середины/конца и по 12 кадров с каждой стороны двух стыков, исходный звук. Сравнить A/B вслепую по шкале 1–5: лицо/узнаваемость, детализация и читаемость текста, естественность движения, плавность стыков, липсинк и аудио, соблюдение промта. Записывать конкретные дефекты и таймкоды; не выдавать автоматическую метрику за оценку лица/липсинка. Дополнительно motion_probe, overlap RGB MAE, luma_step, static_fraction, audio correlation/lag/level. Проверить точную длительность, отсутствие пропусков, зависаний, скачков, изменения личности, аудио (для refine torch.equal draft audio) и соответствие запланированному движению. Не считать низкую разницу кадров плюсом, если видео замерло.

**Отчет:** одна строка на пару (модель / сценарий / seed / режим A/B / качество A и B / стык 1 и 2 / время A и B / delta % / peak VRAM A/B / вердикт / пути к исходным видео и логам). Отдельно CSV/JSON с измерениями каждого отрезка и сводка. Вердикты: лучше / компромисс / без улучшения / хуже / blocked. Выбирать победителя по качеству и времени, не по одному числу: отсутствие критических дефектов и точная длительность обязательны. Снижение качества ради скорости явно отмечать. Только подтвержденные варианты переходят к 2 MP, длинным цепочкам и комбинациям функций. Все остальные остаются экспериментальными/off. Сохранить результаты в HANDOFF и dev/experiments; не объявлять качество подтвержденным без реальных видео.

### Финальная цель — минимальное число режимов (новое уточнение пользователя, приоритет над прежними планами)

Не превращать H3ZeroStudio-Lab в каталог экспериментальных sampler modes. Целевой пользовательский интерфейс: ровно три основные категории генерации:
1. Классический — один проход native Ref2VA (вмерженный Turbo, рабочий baseline).
2. Двухпроходный — один лучший алгоритм по результатам коротких A/B сравнений (Split / Clean / Tiled / последовательный draft-refine / Chain Tiled — кандидаты, не отдельные итоговые режимы).
3. pi-Flow — отдельный режим совместимого pruned checkpoint, pi4 основной кандидат; не смешивать с вмерженным Turbo без доказанной совместимости. Не добавлять PDD.

Сначала снять baseline классического 1-pass на том же финальном разрешении и доставляемой длительности. Сравнить все пригодные двухпроходные кандидаты по качеству и полному времени от старта до готового видео, включая оба прохода, upscaler, decode, save. Для draft/refine дополнительно показать время улучшения готового draft, но не подменять им полное время. На короткой цепочке из 3 x 124 кадров с 22 кадрами overlap сравнить также pi4 при подтвержденной совместимости модели; несовместимые пары обозначить blocked. На каждой модели сохранить одинаковые ref/prompt/seed, целевое разрешение, fps, звуковую дорожку и качество экспорта. Число шагов и расписания могут различаться между алгоритмами: это сравнение готовых режимов; отдельные ablation A/B из предыдущего раздела фиксируют все остальное. Победитель двухпроходного режима должен давать воспроизводимый практический выигрыш относительно 1-pass либо заметный прирост качества с явно указанной ценой по времени и VRAM. Если выигрыш не подтвержден, не делать его рекомендованным автоматически; указать ограничения.

Geiru, Masked Hold, VAE pre-roll, Disk Decode, Sparse Hold, unload encoder и tile sizing — внутренние оптимизации/настройки, а не новые режимы генерации. Включать в итоговый рекомендованный рецепт только подтвержденные улучшения, по возможности автоматически; экспериментальные настройки убрать из обычного UI после выбора победителя (при необходимости отдельная расширенная панель для диагностики). Film Grain остается опцией экспорта. Не удалять старые алгоритмы и не менять пользовательские пресеты до проверки совместимости и миграции: старые проекты должны открываться и воспроизводиться без тихой подмены рецепта/кэша. После тестов предоставить таблицу победителей по моделям и GPU, предложить один рекомендуемый 2-pass по умолчанию, затем упростить интерфейс и проверить регрессию. Не выбирать победителя заранее. Никаких DaSiWa в новой матрице, PDD/Acc LoRA, RTX Finisher. Не запускать повторные длительные тесты до короткого отбора.

### Обязательный эталон двухпроходного режима — проект -1980- (предпочтение пользователя)

Пользователь подтвердил, что визуально и по скорости ему понравился режим последнего проекта -1980-. Не исключать его при упрощении интерфейса. Это не Split/Luna 4+4: сохраненные результаты kind=refine, settings.final_mode=refine (отдельный Draft → Refine). Проверены совпадающие take.psnap.settings и result.models: сегменты 1,2,13–18 Hybrid Turbo V3 RefGate Pruned INT8, 3,4 — 10Eros Max 8stepTurbo Orthfix INT8; одинаковый рецепт. Остальные сегменты без совпадающего сохраненного snapshot не использовать как подтверждение. Точный рецепт сохранен в dev/experiments/benchmark_1980_reference_recipe.json. Не изменять исходный проект/пресет.

Эталон: Draft 8 steps, scale 0.55, LCM/simple; Refine 3 steps, LCM/linear_quadratic, basic schedule, denoise 0.30, refine_sigma 0.30, refine_identity_images=true, refine_seed=-1 (наследует по существующему контракту), CFG 1 (stage cfg=0 наследует), shift_video/audio 12/3, learned upscaler h3_upscaler_sharpness_2000steps_v0.1_fp32.safetensors, 768x1344, 24 FPS, H3Studio Extend, overlap_blocks=2, lock_overlap=true, continuity_ref=false, audio_context_sec=1. Без дополнительных LoRA. Encoder Minimaxh3QPFixed_comfyQuants_int8.safetensors, video VAE minimax_h3_sol_vae_fp16.safetensors, audio VAE minimax_h3_audio_vae_fp32.safetensors. Snapshot acceleration: attention=kitchen, sparse=true, sparse_method=vsa, sparse_keep=10, sparse_start=0.2, veda=true, predictor minimax_h3_r2va_veda_preview_fp8.safetensors, spark=true, spark_mode=fidelity, spark_scope=target-video, topk=.2,warmup=.1, memsave=off. Эти флаги сохранены в настройках, но фактически выбранный backend и сочетание VEDA/Spark/VSA проверять по runtime logs; не утверждать, что все одновременно реально активны.

Короткий отбор: классический 1-pass vs именно этот Hi-Res 8+3 vs Split/Clean/Tiled 4+4 vs Chain Tiled. Включить точную копию рецепта -1980- с FP8 predictor, а также отдельный A/B FP8 vs BF16 при неизменных остальных настройках; не подменять FP8 на BF16 в эталоне без маркировки. При сравнении разных pipeline сохранять одинаковые модель, refs, seed, разрешение, длительность и звук; при сравнении ускорителей изолировать один параметр. Проверить фактические sigmas, число кадров, шаги, активный attention backend. Для короткой общей матрицы использовать те же 3 x 124 кадра, отдельно указать отличие overlap от исходного проекта. Кандидат 8+3 должен быть включен на всех трех выбранных моделях, если совместим. Приоритет — сохранить качество, которое пользователь уже одобрил, и не ухудшить его без доказанного выигрыша. Не объявлять победителя по историческим timestamp дублей: точные phase/wall времена только из измеренных A/B. Если новый алгоритм не выигрывает, оставить существующий Draft→Refine 8+3 в качестве единственного двухпроходного режима. После сравнений сохранить эталон как миграционно совместимый рецепт, даже если другой алгоритм победит; не создавать четвертый основной режим.


## 2026-12-01 — сверка с официальным pi-H3: что совпадает, что упускаем

Сверено по странице `huggingface.co/Lakonik/pi-H3` и по локальному официальному воркфлоу `custom_nodes/ComfyUI-piFlow/workflows/pi-H3-DWD.json` (+ `docs/piH3.md`).

### Совпадает с нашим кодом (проверено, а не по названию)

- сэмплер **Euler** (`KSamplerSelect=euler`) — наш пак требует именно Euler и запрещает внешние SAMPLER/SIGMAS;
- **pi-Flow Scheduler**: `steps=2|4, min_raw_t=0, max_raw_t=0.93 (2 шага) / 0.96 (4 шага), final_step_size_scale=0.6` — в `h3s_gen.piflow_patch_and_sigmas` те же числа;
- **сдвиги 12/3** (`MiniMaxH3SigmaShift=[12,3]`);
- **`DWD Decode`** для пикселей (видео-ВАЕ пропускается) — используем ту же ноду piFlow;
- имена адаптеров `pi_h3_{2,4}step_dwd_adapter_int8_convrot.safetensors` — совпадают с официальными ссылками;
- наши guard’ы (только одноэтапная финальная генерация, pruned-модель из пресета, запрет перегенерации участков) не противоречат официальной схеме;
- `Clamp Denoised` в официальном DWD-воркфлоу **не используется** — его отсутствие у нас не является упущением.

### Упускаем / расходится

1. **База pi-H3 — FL2VA, а не Ref2VA.** Официальный воркфлоу: `UNETLoader = minimax_h3_fl2va_pruned_int8_convrot.safetensors` + `MiniMaxH3ImageToVideo` (условие по первому/последнему кадру). Адаптеры pi-H3 дистиллировались под **FL2VA pruned INT8**. Наш пак работает только с **Ref2VA**, то есть все pi4-прогоны сделаны в нештатной для pi-H3 комбинации: это может быть причиной артефактов/пережигания.
2. **Текстовый энкодер** официально `qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors` (CLIPLoader тип `minimax`). Локально его нет; используем `Minimaxh3QPFixed_comfyQuants_int8.safetensors` (есть ещё nvfp4 и qwen3vl_4b/8b). Отличия в промт-следовании и тоне не исключены.
3. **Разреженное внимание**: официально по умолчанию **Sol-Attn**, а по документации встроенный ComfyUI Sol работает в INT8 и «видимо ухудшает» pi-H3; **Spark-Attn сильно рекомендован** (speed-режим, каждый шаг разрежённый). Наши VSA/SLA — третий путь, не официальный.
4. **Видео-ВАЕ** официально `minimax_h3_video_vae_int8_convrot.safetensors` — локально есть, но в наших тестах стоял `minimax_h3_video_vae_fp16.safetensors`. Для DWD видео-ВАЕ участвует только в кодировании кадров-условий, но расхождение зафиксировать.
5. **Адаптеры без DWD** (`pi_h3_2step_adapter`, `pi_h3_4step_adapter` — видео через ВАЕ-декодер) локально отсутствуют; абляция «DWD против ВАЕ-декода», которую требует задание, без них — BLOCKED.
6. Локально **нет FL2VA-pruned базы** (есть только LoRA `pika_h3_flex_fl2va_v1_bf16`), поэтому штатный pi-H3 на нашей машине сейчас не воспроизводится — это надо либо докачать (Comfy-Org ссылка из docs/piH3.md), либо помечать pi4-результаты как `observational`.


### Вердикты владельца по моделям (критерий «произношение»)

Критерий «произношение» = качество сгенерированной русской речи (голос, разборчивость, липсинк). Машинно-читаемо: `dev/experiments/user_verdicts.json`.

- **`RefGate_Pruned_INT8_convrot` — понравилось произношение** (2026-12-01). Модель структурно несовместима с pi-H3 DWD (AdaLN `96768×17`), поэтому её режимы — обычные расписания (8 шагов LCM/simple, 20 шагов res_multistep); именно её стоит вести в финал по качеству речи.
- **`handtie_v2Sing_hybrid_anatomy_int8_convrot` — неверное ударение** (2026-12-01). Вердикт владельца: слышно неправильное ударение в русской реплике. Промпт и seed не меняем (правило владельца: те же, что в начале серии), поэтому причина не «лечится» правкой текста — это свойство модели на фиксированной строке. В самой строке есть омограф «Проверка связи!» (свя́зи / связи́), модель ставит ударение наугад; `refgate_convrot`, `s3_raw` и `motiontie` на этой же строке отработали верно.
- **`motiontie_v2Sing_hybrid_turbo_int8_minmaxxed` — неверное ударение** (2026-12-01; владелец сначала отметил речь как верную, затем уточнил — ударение неправильное, как у `handtie`). Ключевой образец для гипотезы «turbo + pi4»: distillation-bake turbo_lora `arm1_v3_…Pika_DMAD` strength 1.0, при этом AdaLN `96768×8` → pi4 структурно разрешён. Сравнение motiontie 8 шагов LCM против motiontie + pi4 прямо показывает, даёт ли двойная дистилляция пережигание.
- **`s3_raw_int8` — произношение верное (понравилось)** (2026-12-01). pi4-совместима (50 AdaLN `96768×8`), turbo не заявлена → ведущий кандидат по линии pi-Flow наряду с `refdelta`; `RefGate_Pruned_INT8_convrot` тоже с положительным вердиктом, но pi4 для неё закрыт раскладкой.
- `MiniMax-H3_DenoMix_ref2va_pruned_int8_v3` — произношение не понравилось, исключён из тестов, файл вынесен в `H:/ComfyUI-Easy-Install/_waste` (не удалён безвозвратно).
- `cleantie_v2Sing_hybrid_base_int8_convrot` — произношение не понравилось, исключён из тестов, файл там же.

«Произношение» — **только пометка владельца**, автоматическую проверку речи (whisper, CER/WER, липсинк-метрики) не делать и тесты под неё не запускать. Вердикт фиксируется в `dev/experiments/user_verdicts.json` и не влияет на выбор режимов генерации/ускорения.

### Следствие для текущих тестов

Все pi4-прогоны на Ref2VA (DenoMix, 10Eros, cleantie, handtie, Singularity Pruned, s3_raw) — **вне спецификации pi-H3** и годятся только как наблюдение; вывод «пережигание от продления» от этого не меняется (там сравнивались extend и cut внутри одной модели), но приписывать эффекты pi-Flow по этим числам нельзя. Для штатной проверки нужен FL2VA pruned INT8 + 32B-энкодер (+ по желанию Spark-Attn) — решение о докачке за владельцем.


### UI policy: retain advanced modes (latest user decision)
Keep three main modes: Classic, best two-pass (1980 Hi-Res 8+3 is the approved reference), and pi-Flow. Preserve other algorithms in a collapsed Advanced Modes section by default, with Experimental labels and compatibility guards where needed. Only remove an algorithm entirely after comparative tests establish that it has no useful quality, speed, VRAM or workflow advantage, or is unsupportable. A slower mode may still be useful for 2 MP or 16 GB VRAM. Keep existing projects, presets, recipe IDs and cache compatibility; do not silently migrate their algorithms. Advanced modes must remain explicitly selectable, not merely hidden dead code. Do not remove anything before test results. This clarification supersedes earlier instructions to remove losing modes from the main interface, but PDD/Acc LoRA and RTX Finisher remain excluded.

### Обязательная отдельная матрица ускорения (уточнение пользователя)

Сначала проверить runtime /h3lab/options.accel и активный GPU. На момент проверки 2026-12-01: Kitchen, Sage, Flash, PyTorch, VSA/SLA node, Spark kernels/node, VEDA, torch.compile доступны; TeaCache недоступен. В models/veda найден Ref2VA preview FP8, но Ref2VA BF16 не найден ни в списке предикторов API, ни в зарегистрированной папке. Не путать T2VA predictor и ошибочно попавший в папку video VAE с Ref2VA predictor. BF16 проверить при наличии корректного файла; иначе BLOCKED. Не скачивать неизвестный файл и не подменять dtype молча.

Важный факт из h3s_accel.py apply(): spark=true исключает VSA и VEDA даже если их флаги true. Поэтому сохраненный рецепт -1980- вероятнее всего Spark Fidelity, но фактическую активацию подтвердить логами. При Spark failure VSA/VEDA не включаются автоматически в этом же вызове. Runtime fallback на dense также возможен для коротких последовательностей (min_tokens=12288). Не считать флаг или строку applied доказательством выполнения sparse kernel. Снимать число dense/sparse/fallback calls и фактический backend отдельно для Low/High, либо отметить отсутствие телеметрии.

Блокер честного A/B: h3s_accel.accel_sig сейчас не включает sparse, sparse_method, sparse_keep, sparse_start, хотя h3s_models.Resolver использует его для patched model cache. Перед benchmark устранить это с профильным тестом ключей и проверкой соответствия segment cache, либо изолировать каждый прогон чистым процессом/модельным кэшем. Лог sparse(vsa ...) сейчас печатает vsa даже при SLA; исправить/проверять фактическую настройку. Spark выключает Comfy compiler/aimdo глобально на сессию: для корректного A/B фиксировать состояние compiler/graphs и при пустой очереди использовать отдельную чистую сессию либо одинаковую отключенную конфигурацию для всех сравниваемых вариантов; не смешивать эффекты.

Матрица первого отбора: Hybrid Turbo V3, те же 3 коротких отрезка x 124 кадра, тот же seed/refs/prompts, финал 768x1344, CFG 1, 24 FPS. Сначала классический 8-step (реальный рабочий sampler/scheduler), затем Hi-Res 8+3 проекта -1980- для лучших ускорителей. Сравнение проводится при неизменном алгоритме, разрешении, steps/sigmas, VAE, overlap, LoRA и экспорте.

A. Dense only: PyTorch SDPA, Kitchen, SageAttention, FlashAttention (по одному). Все sparse/VEDA/Spark/TeaCache/compile OFF. Выбрать лучший dense backend с учетом качества и времени.
B. На выбранном dense backend: dense baseline, VSA 10% keep/start=.2, SLA 10% keep/start=.2, VEDA Ref2VA FP8 only, VEDA Ref2VA BF16 only (если установлен), Spark Fidelity topk=.2 target-video, Spark Speed topk=.2 target-video. Один sparse метод за раз; отдельно воспроизвести точный сохраненный рецепт -1980- (Kitchen + Spark Fidelity с остальными сохраненными флагами), проверить что он эквивалентен Spark-only по реально активному механизму. Для VSA/SLA и VEDA не предполагать возможность полезного стека: совместное включение только отдельный эксперимент после одиночных режимов и проверки hooks.
C. Для 1–2 победителей: VSA/SLA keep 10/20%, Spark topk .2/.3, fidelity vs speed, если применимо. Проверить low-pass и high-pass по отдельности: малая сетка/короткий клип могут вызвать dense fallback, который не является ускорением. Если при 124 кадрах sparse фактически не работает, добавить парный более длинный (например 209 кадров) либо 2 MP тест только для соответствующей ветки, с одинаковыми условиями в A/B и в пределах бюджета. Не менять длительность только для B.
D. Дополнительные оптимизации отдельно: torch.compile OFF/ON (Inductor; cudagraphs только если совместимо, без Spark до подтверждения); измерять первый compile, warm reuse, смену длины/разрешения и итоговую стоимость короткой серии. Unload text encoder OFF/ON и memsave OFF/поддерживаемые режимы при нехватке VRAM — измерить отдельно, это экономия памяти, не обещание ускорения. TeaCache BLOCKED до установки совместимого узла; при появлении проверить OFF vs .10/.15 с контролем качества; не смешивать с pi4 или другими ускорителями без подтверждения. Sparse Hold отдельно по ранее описанному A/B SOL/SLA, без принудительного VEDA.
E. Повторить лучший dense baseline и 1–2 реально ускоряющих варианта на RefGate ConvRot и 10Eros. Для pi4 отдельный тест: native dense vs победители sparse, только совместимые checkpoint/adapter и поддерживаемые hooks, без stacking Turbo/PDD, с фактическим числом DWD steps. Проверить на RTX3090, затем RTX5060Ti при возможности (kernel/GPU-specific); не переносить результаты между GPU автоматически.

Результаты: cold и warm отдельно, одинаковый режим прогрева и отсутствие целевого AV cache; model load/patch/compile, seconds per denoising step, total end-to-end каждого сегмента и всей цепочки, Low/High отдельно, реальное число model evals, peak VRAM allocated/reserved, RAM, fallback counts, ошибки/OOM. Сохранять MP4, кадры стыков и слепые оценки лица, движения, текста, речи/липсинка, артефактов и стабильности; не выбирать только по секундомеру. Для финалистов второй seed и смена порядка A/B. Нулевой выигрыш/неактивный kernel отмечать явно. Выбрать рекомендованный acceleration recipe для Classic, лучшего 2-pass и pi-Flow по каждому совместимому GPU/модели; если один вариант универсален, использовать его. В основном UI минимум переключателей (рекомендуемое ускорение/без sparse), остальные ручные backend, topk, threshold, compile и экспериментальные режимы — Advanced. Не удалять старые рецепты до результатов. PDD/RTX Finisher исключены.

Дополнительно: motion_context_regression_final.log уже завершился: 278 passed, 1 skipped, 1 deselected, 5 warnings, TEST_EXIT=0. Это CPU/regression, не GPU оценка.

## 2026-12-01 — режимы продления и «пережигание»: что проверено, что в очереди

Задача владельца (дословно): провести тесты в ноде ComfyUI-H3ZeroStudio-Lab на видео с переходами 4–5 сегментов, человек по референсу; тесты на генерации pi 4 шага; сравнить режимы продления и выявить причину пережигания картинки — она из модели или из режима продления. Референс: `output/h3_sheet_00016.png` (скопирован в `input/ref_person.png`).

### Факты, уже установленные на диске (не гипотезы)

1. **Проверка списка моделей владельца.** Запрошены `10Eros_Max_8stepTurbo_v1.0_hybrid-int8_HQ`, `dasiwa_minimax_h3_ref2va_v5xs_pruned_graviton_int8_row-wise_convrot_runtime_mixed`, `minimax_h3_ref2va_pruned_int8_convrot.safetensors`. На диске: вместо первого — `10Eros_Max_8stepTurbo_v1.0_ref2va_orthfix_int8.safetensors` (**владелец подтвердил: брать orthfix**); второго нет вообще (в `models/loras/minimax/` лежит только LoRA `...DasiwaREF2VAHybridV1_0...`) → **BLOCKED**; третьего под таким именем нет — близкие `RefGate_Pruned_INT8_convrot.safetensors` (не совместим с pi4) и непретный `minimax_h3_ref2va_int8_convrot.safetensors`.
2. **Совместимость с pi-H3 DWD** (гард `h3s_gen.piflow_has_pruned_layout`: 48 AdaLN-блоков `96768×8`), проверено чтением заголовков safetensors, без загрузки модели: совместимы `10Eros…orthfix_int8` (50), `MiniMax-H3_DenoMix_ref2va_pruned_int8_v3` (50), `Minimax-h3_Singularity_ref2va_Pruned_v1.3_int8` (50), `cleantie_v2Sing…`, `handtie_v2Sing…`, `minimax_h3_ref2va_quantfunc_int4_r64_base`, `s3_raw_int8`. **Не совместимы** `RefGate_Pruned_INT8_convrot` и `minimax_h3_hybrid_Turbo V3.0_RefGate_Pruned_INT8`: у обоих раскладка `96768×17` (F32) → pi4 на них отклоняется, гард не обходить.
3. **Режим high_mode на выход не влиял.** Семь прогонов (split / clean / tiled при тайлах 896×704, 512×512 и 1408×768, `final_mode=luna`, 6 с, 1 МП) дали **побитово одинаковые** латент и MP4 (`latent 303bcbf86cc7`, `mp4 0b7d5beed73e`), время 379.7–384.1 с. Тайл 512×512 (6–8 плиток) и тайл 1408×768 (плитка больше кадра) не могут дать одинаковый результат → **режим/плитки до сэмплера не доходят**. Причина не найдена (проверено: в очередь уходит корректный JSON, `normalize_project` значения сохраняет, ветка `if luna:` на строке 1709 существует, широких `except` в `nodes.py` нет). Это противоречит записи выше («Нельзя считать Split и Clean одинаковой траекторией») — считать открытым дефектом.
4. Для разбора в `h3s_luna/luna_two_pass.py` и `h3s_gen.py` добавлена временная диагностика `_dbg(...)` (пишет `output/h3labstudio/_high_mode_debug.jsonl`: `ev=branch|enter_two_pass|two_pass_done`, режим, вызван ли DENO, тайлы, `low_s/high_s`, md5 видео-латента). Маркеры работают после перезапуска ComfyUI. **Убрать после разбора.** Первая версия диагностики была неисправна (`comfy.model_management.base_path` не существует) — прогон 399 с потрачен частично впустую, строка не писалась; исключение теперь не глушится молча.
5. **Новый инструмент:** `dev/experiments/extend_modes_matrix.py` — сравнение режимов продления (`lock2` extend+залоченный стык, `free2` extend без лока, `ov1` overlap 1 блок, `cut` независимые отрезки) × режимы генерации (`t8lcm` 8 шагов LCM/simple — встроенная turbo, `pi4` DWD, `luna` 4+4) × модели, цепочками по N отрезков, с ожиданием пустой очереди и отдельными project id. Отчёт: `dev/experiments/extend_modes_status.json`. Флаг `--sparse vsa:10:0.2` включает разреженное внимание как в задании владельца.

### Очередь (поставлена 2026-12-01, порядок сохраняется)

| Строка | Модель | Режим | Цепочки | Отрезков |
|---|---|---|---|---|
| 1 | `MiniMax-H3_DenoMix_ref2va_pruned_int8_v3` | pi4 (4 шага, euler) | lock2, cut | 4×124 |
| 2 | `10Eros…orthfix_int8` | pi4 | lock2, cut | 4×124 |
| 3 | `10Eros…orthfix_int8` | t8lcm + VSA 10 % start .2 | lock2, cut | 4×124 |
| 4 | `RefGate_Pruned_INT8_convrot` | t8lcm + VSA 10 % start .2 | lock2, cut | 3×124 |
| 5 | `minimax_h3_hybrid_Turbo V3.0_RefGate_Pruned_INT8` | t8lcm + VSA 10 % start .2 | lock2, cut | 3×124 |

Владелец отдельно указал: для строк 4–5 — **без pi-Flow** (модель несовместима) и **без 20 шагов**, потому что turbo у них влита; отсюда 8 шагов LCM/simple. Вариант 13 % SLA не запускался (удвоение времени) — при необходимости отдельная пара.

### Задание на продолжение

1. Дособрать измерения по каждой цепочке: фактические сигмы, шаги/сэмплер, время Low/High отдельно, wall до предпросмотра, peak VRAM allocated/reserved, число кадров и аудиосэмплов, `model_calls` DENO, `audio_equal`/хэши; сохранять MP4 отрезков и контактные листы по стыкам.
2. Ответить на главный вопрос: **пережигание — от режима продления или от модели**. Изоляция: внутри одной модели и одного seed сравнить `lock2`/`free2`/`ov1` против `cut`; затем сравнить модели при одинаковых условиях.
3. Закрыть дефект из п. 3: почему `high_mode` и размеры тайлов не влияют на результат (смотреть маркеры `_high_mode_debug.jsonl`, при подтверждении — проверить ключ кэша и передачу `tile_config` в DENO; не менять DENO).
4. Дозакачать/подтвердить отсутствующие чекпоинты (`dasiwa…graviton…`, вариант `10Eros…hybrid-int8_HQ`) либо зафиксировать их как BLOCKED в отчёте.
5. После матрицы — вернуться к обязательному эталону `-1980-` (Draft 8 + Refine 3) и к матрице ускорения; не объявлять победителя режима двухпроходной генерации до сравнения с этим эталоном. Затем полный `pytest tests/` и фиксация результатов здесь.


### pi4 and Turbo: isolate possible double-distillation overexposure (user hypothesis)

Official references: https://huggingface.co/Lakonik/pi-H3 and https://github.com/Lakonik/ComfyUI-piFlow/blob/main/docs/piH3.md . Official pi-H3 example loads multimodalart/MiniMax-H3-Pruned then the matching adapter; official Comfy workflow uses FL2VA pruned, not a Turbo merge. Our tests remain Ref2VA only. This is a plausible hypothesis, NOT a proven cause. DWD directly predicts RGB and is another possible source of color clipping. Upstream also warns of quality degradation with built-in INT8 sparse attention.

Local header confirms 10Eros Orthfix is merged from 10Eros_Max_8stepTurbo_v1.0_hybrid and minimax_h3_ref2va_pruned_bf16, with additional orthogonal patch. Thus structural compatibility alone does not establish semantic compatibility with DWD. DenoMix and Singularity pruned INT8 have no metadata confirming whether Turbo is merged; do not call either clean base until provenance is verified. Local minimax_h3_ref2va_quantfunc_int4_r64_base has pruned shape, but its INT4 quantization is a confound and runtime compatibility must be established. Prefer a verified non-Turbo Ref2VA pruned INT8/BF16 checkpoint; if unavailable record BLOCKED. Do not fetch a FL2VA model or bypass guards. Hybrid Turbo V3 and RefGate ConvRot remain structurally blocked for pi4.

Before more long pi4 chains: use one 124-frame Cut at identical seed/ref/prompt/resolution/CFG/shift/lighting. Dense attention only, disable all optional acceleration and export color correction; save raw decoded float/color clipping statistics (near-white fraction, RGB saturation, mean luminance, contrast) before encoding, and MP4. A: clean non-Turbo pruned Ref2VA native baseline with its own recommended schedule; B: same base + pi4 DWD (Euler, max_raw_t=.960, final_step_size_scale=.6); C: 10Eros Turbo native 8-step LCM/simple; D: same 10Eros + pi4 DWD (existing experimental combination). Compare B/D first, C/D and A/B as controls; differing base families/quantizations confound causality. If possible use matched parent and merged Turbo with identical quantization; otherwise label comparison observational. If adapter is available, additional same-base pi4 non-DWD vs DWD isolates direct pixel head (separate adapter, no VAE decoding of DWD output). Do not alter production pi scheduler to disguise clipping. Then repeat A/B with Extend on 3 short segments, isolate locked context vs independent Cut, before reintroducing Spark/VEDA/VSA individually. If overexposure is already present in Cut only with Turbo+pi4, prioritize incompatibility with merged weights; if both clean and Turbo pi4 show it, investigate adapter/DWD color contract, scheduler and backend; if it grows only with Extend, inspect carried latents/locking. Report outcomes and logs, not assumptions. Do not interrupt the active GPU queue. No source code or production presets changed for this hypothesis.

### pi-Flow: обязательное сравнение ускорителей отдельно (уточнение пользователя)

После пилота на проверенной Ref2VA pruned без Turbo (если чистая база отсутствует, пометить BLOCKED; DenoMix/Singularity с неизвестным происхождением не объявлять чистой базой) сравнить pi4 DWD на разных ускорителях. Не переносить результаты 8-step/HiRes на pi4: всего четыре оценки модели, прогрев sparse и компиляция могут дать иной баланс. 10Eros Orthfix + pi4 — только отдельный диагностический эксперимент с вмерженным Turbo, не эталон. Hybrid Turbo V3 и RefGate ConvRot исключены из pi4 по несовместимой раскладке. Не устанавливать FL2VA, PDD/Acc LoRA, RTX Finisher. Не обходить проверку pruned.

Фикстура: сначала один Cut 124 кадра, 768x1344, 24 FPS, одна и та же модель/квантование, seed, ref образа и лица, промпт с движением, русской репликой и текстом, Euler, CFG=1, shift 12/3, один и тот же pi_h3_4step_dwd_adapter_int8_convrot, max_raw_t=.960, final_step_size_scale=.6, одинаковые фактические sigmas, без цветокоррекции и без AV cache. Затем baseline и успешные 1–2 ускорителя повторить на цепочке 3x124, overlap 22, H3Studio Extend, lock_overlap ON, отдельно второй seed. Не скрывать пережигание коррекцией. Режимы менять строго по одному, использовать отдельные project IDs.

1. Dense only: PyTorch SDPA, Kitchen INT8, SageAttention, FlashAttention. Выбрать безопасный контроль и лучший dense. Все Spark/VEDA/VSA/SLA/TeaCache/compile OFF.
2. На выбранном dense backend: baseline без sparse; VEDA Ref2VA FP8 only; VEDA Ref2VA BF16 only (если появился корректный predictor); Spark Fidelity topk=.20; Spark Speed topk=.20; VSA keep=10%, start=.2; SLA keep=10%, start=.2. У Spark scope=target-video. Каждый sparse механизм отдельно. VSA/SLA проверять с особым вниманием к официальному предупреждению о деградации качества INT8 sparse на pi-H3. Не складывать VEDA/Spark/VSA. Если Spark или VEDA не могут реально работать на DWD, отметить UNSUPPORTED или DENSE_FALLBACK, не объявлять выигрыш.
3. Для финалистов: Spark topk=.30, VSA/SLA keep=20%, SLA 13% как отдельный вариант при необходимости. Проверить фактическое число плотных и sparse вызовов на 4 шагах: min_tokens=12288 и warmup могут оставить короткий клип полностью dense. Если так, провести парный тест 209 кадров (или большее разрешение при равном бюджете) только для этой ветки, одинаково для A и B. Не менять длительность только ускоренному варианту. pi2 — дополнительный отдельный отбор (с собственным 2step adapter и max_raw_t=.930), не подменять им pi4.
4. torch.compile OFF/ON отдельно, только совместимые режимы, измерять cold compile и warm; TeaCache сейчас отсутствует и не включать в основную 4-step матрицу; memsave и выгрузка энкодера отдельные тесты памяти. Sparse Hold для pi4 пока не валидирован, не обходить guard. Проверить RTX3090, потом RTX5060Ti при доступности; результаты не переносить между архитектурами автоматически.

Контроль реализации: текущий Resolver применяет accel до piflow_patch_and_sigmas (загрузка DWD adapter), поэтому нужно доказать, что после adapter hooks не потеряны/не заменены и реально действуют во всех четырех шагах. Фиксировать steps, переданные Spark, фактическое число model evaluations, backend, kernel/fallback counters, не только флаги applied. Spark исключает VSA/VEDA и меняет глобальное состояние compiler/aimdo: одинаковое состояние чистых сессий, без прерывания чужой очереди. Исправить/изолировать ошибку accel_sig sparse settings до A/B. Последняя проверка /h3lab/options: dense 4 backend, Spark kernels/node, VEDA FP8, VSA/SLA node, compile доступны; TeaCache и Ref2VA BF16 predictor не обнаружены. Доступность узла не равна совместимости с pi4.

Отчет по каждому A/B: checkpoint/adapter/version/GPU, фактические sigmas/backend, time load/conditioning/patch, sampling time, seconds per actual step, DWD decode, audio decode, save, wall total, peak VRAM allocated/reserved, RAM, FPS/frame count/audio sample count, fallback counts, errors. Raw RGB до экспорта: средняя яркость, доля пересвеченных пикселей, поканальный clipping/насыщенность, контраст, детали; визуальная оценка лица, движения, текста, речи/липсинка и стыков. Сохранять MP4 и контактные листы. Сравнить с pi4 dense того же checkpoint, а также с Classic 8 и эталонным HiRes 8+3 в общей итоговой таблице, не путать effect accelerator и effect model/schedule. Ускоритель допускается в рекомендуемый pi-Flow только если фактически активен, дает выигрыш по полному времени или памяти без критической деградации/пережигания, воспроизводится на втором seed и Extend. Если dense лучший, оставить dense по умолчанию. Остальные рабочие варианты в Advanced. Записать результаты в HANDOFF, не запускать дубли и не прерывать текущую очередь.


### Latest user decision: exclude VEDA BF16
The downloaded DeepBeepMeep WanGP Ref2VA BF16 predictor is incompatible with the installed VEDA loader (wangp-h3-veda-v1 vs miowtion-veda-predictor-v1); user confirmed earlier failed tests and requested removal. Remove this file from models/veda, do not download or convert it again. Exclude VEDA BF16 entirely from all active benchmark matrices; VEDA Ref2VA FP8 remains. This supersedes all previous BF16 test instructions. Dense backend and sparse mechanism are separate choices: explicitly benchmark Kitchen alone and Kitchen + VEDA FP8, Kitchen + Spark Fidelity/Speed, Kitchen + VSA, Kitchen + SLA where compatible, including pi4. Spark is mutually exclusive with VEDA/VSA/SLA; verify actual runtime dense fallback/backend rather than flags. Compare best alternative dense backend paired with winning sparse method if useful. No production settings or active GPU jobs changed.


### Latest user decision: simplify benchmark scope (2026-12-01)
Exclude PyTorch SDPA as a standalone benchmark candidate and recommended acceleration profile; the user considers it too slow. Use Comfy Kitchen as the dense baseline; compare SageAttention and FlashAttention where compatible, plus Kitchen + VEDA FP8, Spark Fidelity/Speed, VSA/SLA and other previously agreed optimizations. Apply this to Classic, two-pass and pi-Flow. Do not remove internal SDPA fallback required for compatibility or change existing projects. Exclude all dedicated Cut versus Extend comparisons. Evaluate continuation variants against the standard H3Studio Extend on the same short chain (3-4 x 124 frames), comparing quality, time, seam stability, overexposure and VRAM. A single independent short clip may still be used for model/accelerator screening; do not run a separate Cut chain as a control. This supersedes older matrices requiring SDPA or Cut-vs-Extend. Do not interrupt the active GPU job or delete existing results.


### Latest user decision: shortlist two checkpoints per generation family (2026-12-01)
Goal: narrow the tested checkpoints to TWO finalists for pi-Flow and TWO finalists for Turbo two-pass (primary + reserve in each family). Do not declare a winner in advance. For pi-Flow prefer verified non-Turbo Ref2VA-compatible pruned hybrids with actual DWD compatibility, including Ref-Delta r1024 and Hybrid B25-49 if available; other eligible models only if not excluded by the owner. Turbo group: Hybrid Turbo V3, 10Eros Orthfix, RefGate ConvRot (verify Turbo provenance; do not assume from group label), and other owner-approved compatible checkpoints. Use the exact approved -1980- Draft 8 + Refine 3 recipe as initial two-pass reference, then compare alternative algorithms only after the high_mode defect is resolved. Rank checkpoints within each family, not pi4 versus Turbo as a model-only ablation. First screen one 124-frame 768x1344 clip using Kitchen dense, same reference, seed, prompt appropriate to actual duration; then select promising candidates and compare standard H3Studio Extend chains 3-4 x 124, with second seed and music scenario for finalists. Respect owner pronunciation verdicts; no automated speech scoring. Reject critical face/identity drift, overexposure, frozen motion, bad seams, broken audio, incompatible runtime or unacceptable pronunciation. Record visual quality, total wall time, peak VRAM, actual acceleration/backend, and stability. Prefer one best quality/speed balance and a useful reserve with a distinct advantage (quality, speed or VRAM); if fewer than two qualify, report that rather than force a selection. Compare acceleration recipes on shortlisted checkpoints instead of exhaustively testing every model with every accelerator. No standalone PyTorch SDPA, no Cut-vs-Extend comparisons, no VEDA BF16, no PDD/RTX; preserve existing projects and other selectable models. User has not authorized deleting non-finalists. Do not interrupt existing GPU jobs. Final report: two ranked pi candidates and two ranked Turbo two-pass candidates, evidence and recommended recipe per model/GPU, or explicit blockers.


### Шортлист двухпроходной (Turbo) линии — 10Eros Orthfix + Hybrid Turbo V3 (решение владельца, 2026-12-01)

Для двухпроходных режимов достаточно двух чекпоинтов: `10eros` (`10Eros_Max_8stepTurbo_v1.0_ref2va_orthfix_int8`) и `hybrid_turbo_v3` (`minimax_h3_hybrid_Turbo V3.0_RefGate_Pruned_INT8`). Оба — turbo-влитые, оба с верным произношением (вердикты владельца), оба `final_mode=luna` высокого разрешения не поддерживают через pi (AdaLN `96768×17` у hybrid_turbo_v3).

Что это значит для работы: матрица двухпроходных режимов (Classic 1-pass, точный `-1980-` Draft 8 + Refine 3, Split/Clean/Tiled 4+4, Chain Tiled Refine) гоняется **только на этих двух** моделях. Блокер прежний и обязательный: сначала починить дефект `high_mode` (режим и тайлы не влияют на выход), иначе прогоны бессмысленны. Кросс-модельное сравнение pi4 против turbo как отдельная абляция не делается — сравнение идёт внутри модели.

### Priority clarification: generation algorithms remain the main objective (2026-12-01)
The two-checkpoint-per-family shortlist is ADDITIONAL, not a replacement goal and not a prerequisite that postpones the main task. The primary objective remains a controlled comparison of generation modes, continuation methods and acceleration recipes, leading to three simple main UI modes: Classic, best two-pass, and pi-Flow. Try to identify two suitable checkpoints for pi-Flow and two for Turbo/two-pass as representative test platforms. Use the representative models to compare generation algorithms WITHIN each model at fixed seed, refs, target resolution, delivered duration and audio; compare total end-to-end time, quality, seams and VRAM. For Turbo compare Classic native one-pass, exact -1980- Draft 8 + Refine 3, Split/Clean/Tiled 4+4 and Chain Tiled Refine where compatible, resolve high_mode defect first. For pi compare pi2/pi4 with their own correct adapters and native reference on compatible non-Turbo models; do not stack Turbo and pi. Compare supported acceleration recipes on the representative models, including Kitchen + VEDA FP8, Spark, VSA/SLA; test standard H3Studio Extend against continuation improvements. No standalone SDPA, no Cut-vs-Extend, no VEDA BF16, no PDD/RTX. Do not spend the whole GPU budget ranking models or wait for a perfect shortlist before starting useful mode comparisons; proceed with confirmed compatible representatives and update shortlist from evidence. Preserve previous mandatory algorithm/acceleration/continuation tasks, user verdicts, approved -1980- reference and advanced modes. The final deliverable is primarily a ranked generation-mode comparison and recommended configurations, with the two models per family as a secondary outcome. No production settings, active jobs or existing results changed.
