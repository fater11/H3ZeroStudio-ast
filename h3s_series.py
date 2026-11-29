"""Серия связанных отрезков из одной идеи: делим время ролика по бюджету токенов и пишем промты.

Пользователь даёт идею и длительность — модуль решает, на сколько отрезков их резать (обучаемый диапазон H3
124–362 кадра и бюджет токенов конкретной карты), как связать соседние отрезки (жёсткий стык или продолжение
с перекрытием) и в каком виде отдать задание модели-писателю. Промты пишет LLM, а если её нет — работает
шаблонный писатель, поэтому серию можно собрать и офлайн.

Вся арифметика кадров и токенов — наша (h3s_core + h3s_budget); форматы промтов — наш H3 Ref2VA.
"""
import json, math, re

from . import h3s_core as core
from . import h3s_budget as budget_mod
from . import h3s_song_split as song_split

# Дольше ~13 с отрезок не делаем: время генерации почти не зависит от длины (фиксированный оверхед на
# запуск модели и на ВАЕ), поэтому две десятисекундные части выходят быстрее и ровнее одной двадцатисекундной.
# 17·18+5 = 311 кадров = 12,96 с нового материала.
MAX_BLOCKS = 18
BEAT_MIN_BLOCKS = 3                     # ≈2.1 с нового материала на отрезок — короче уже не отрезок
ROLES = ("начало", "развитие", "поворот", "финал")


def _tokens_for(frames, w, h, ref_images=0, ref_video_frames=0, cards=()):
    return budget_mod.segment_tokens({"frames": frames}, w, h, ref_images=ref_images,
                                     ref_video_frames=ref_video_frames, cards=cards)


def beat_limit_blocks(w, h, budget, overlap_blocks=1, ref_images=0, ref_video_frames=0, cards=()):
    """Сколько блоков нового материала (по 17 кадров) влезает в один отрезок по бюджету токенов."""
    overlap = core.overlap_frames(overlap_blocks) if overlap_blocks else 0
    best = 0
    for blocks in range(BEAT_MIN_BLOCKS, MAX_BLOCKS + 1):
        frames = 17 * blocks + (overlap if overlap else 5)
        if frames > core.TRAINED_MAX_FRAMES:
            break
        if not budget_mod.fits(_tokens_for(frames, w, h, ref_images, ref_video_frames, cards), budget):
            break
        best = blocks
    return best


def _split_even(total_blocks, parts):
    """Разложить блоки по отрезкам как можно ровнее (разница не больше одного блока)."""
    base, extra = divmod(int(total_blocks), max(1, int(parts)))
    out = [base + (1 if i < extra else 0) for i in range(max(1, int(parts)))]
    return [b for b in out if b > 0]


def plan_beats(idea, seconds, w=1344, h=768, budget=None, overlap_blocks=1, beats=None,
               min_blocks=BEAT_MIN_BLOCKS, ref_images=0, ref_video_frames=0, cards=(), fps=core.FPS,
               cut_every=3, exact_frames=None):
    """План серии: отрезки, их кадры, связь между ними и оценка токенов.

    `seconds` — сколько всего нового материала (перекрытия в него не считаются), `beats` — желаемое число
    отрезков (None: столько, сколько нужно по бюджету). Сумма нового материала точно равна запрошенному времени.

    `cut_every` — каждый N-й отрезок начинает новую сцену (`link: cut`, без перекрытия). Цепочка продолжений
    копит материал предыдущих отрезков, и картинка постепенно пережаривается: насыщенность и контраст уезжают
    вверх. Новая сцена сбрасывает это накопление. 0 — тянуть одну сцену на всю серию.
    """
    content = int(round(float(seconds) * fps))
    if content <= 0:
        raise ValueError("Серия: длительность ролика должна быть больше нуля")
    budget = int(budget if budget is not None else budget_mod.budget_tokens())
    overlap_blocks = max(0, min(core.MAX_OVERLAP_BLOCKS, int(overlap_blocks)))
    cut_every = max(0, min(50, int(cut_every or 0)))
    total_blocks = max(1, int(round(content / 17.0)))
    limit = beat_limit_blocks(w, h, budget, overlap_blocks, ref_images, ref_video_frames, cards)
    if limit < max(1, int(min_blocks)):
        raise ValueError(f"Серия: даже {17 * max(1, int(min_blocks))} кадров не влезают в бюджет "
                         f"{budget} токенов — уменьшите разрешение или референсы")
    limit = max(1, min(int(limit), MAX_BLOCKS))            # потолок по времени, не только по бюджету
    count = max(1, math.ceil(total_blocks / limit))
    if beats:                                             # просили меньше отрезков — но не длиннее 13 с
        count = max(count, int(beats))
    count = max(1, min(count, math.ceil(total_blocks / max(1, int(min_blocks)))))
    blocks = _split_even(total_blocks, count)
    if len(blocks) > 1 and blocks[-1] < max(1, int(min_blocks)) and blocks[-2] > max(1, int(min_blocks)):
        take = max(1, int(min_blocks)) - blocks[-1]      # не оставляем огрызок в конце
        blocks[-2] -= take
        blocks[-1] += take
    beats_out, cursor = [], 0
    for i, b in enumerate(blocks):
        fresh = bool(i and cut_every and i % cut_every == 0)   # новая сцена: сбрасывает пережарку
        ov = core.overlap_frames(overlap_blocks) if (i and not fresh and overlap_blocks) else 0
        frames = 17 * b + (ov if ov else 5)
        new_frames = 17 * b
        beats_out.append({"index": i, "blocks": b, "frames": frames, "overlap": ov,
                          "overlap_blocks": overlap_blocks if (i and not fresh) else 0,
                          "new_scene": fresh,
                          "new_frames": new_frames, "start_frame": cursor,
                          "seconds": round(new_frames / fps, 3),
                          "link": "extend" if (i and not fresh) else "cut",
                          "role": ROLES[min(len(ROLES) - 1, int(round(i * (len(ROLES) - 1) / max(1, len(blocks) - 1))))]
                          if len(blocks) > 1 else "начало+финал",
                          "tokens": _tokens_for(frames, w, h, ref_images, ref_video_frames, cards)})
        cursor += new_frames
    # Финальный фильм должен быть не короче песни: сетка H3 даёт 17k кадров нового материала, то есть
    # 714 кадров на 30 с песни. Последний отрезок добирает блоки, а лишние кадры срежет маркер конца
    # (`end`), поэтому не теряется ни конец песни, ни последняя вокальная фраза.
    film = int(exact_frames or 0)
    if film > cursor:
        extra = int(math.ceil((film - cursor) / 17.0))
        last = beats_out[-1]
        if last["blocks"] + extra > limit:
            raise ValueError(f"Серия: чтобы дотянуть фильм до {film} кадров, последний отрезок выходит "
                             f"за предел {limit} блоков — добавьте отрезок или уменьшите песню")
        last["blocks"] += extra
        last["new_frames"] = 17 * last["blocks"]
        last["frames"] = last["new_frames"] + (last["overlap"] if last["overlap"] else 5)
        last["seconds"] = round(last["new_frames"] / fps, 3)
        last["tokens"] = _tokens_for(last["frames"], w, h, ref_images, ref_video_frames, cards)
        cursor += extra * 17
    # `seconds`/`frames` — это фильм (по песне), `timeline_*` — сетка H3, которая может быть длиннее на блок
    return {"idea": str(idea or "").strip(), "seconds": round((film or cursor) / fps, 3),
            "requested_seconds": float(seconds),
            "film_frames": film or cursor, "timeline_frames": cursor,
            "timeline_seconds": round(cursor / fps, 3),
            "frames": cursor, "width": int(w), "height": int(h), "budget": budget,
            "limit_blocks": limit, "overlap_blocks": overlap_blocks, "cut_every": cut_every, "beats": beats_out,
            "over_budget": [b["index"] for b in beats_out if b["tokens"] > budget]}


# ---------------------------------------------------------------- клип под песню
# Планы кадра: припев — лицо крупно (хук), остальное чередуется, чтобы клип не был одним планом.
SHOTS = ("close", "medium", "wide", "detail")
SHOT_TEXT = {
    "close": "a close-up of the performer singing straight into the lens, the mouth clearly visible and in "
             "time with the words",
    "medium": "a medium shot: the performer in the middle of the space around them, still lip-syncing",
    "wide": "a wide shot: the performer smaller inside the space, the room or street around them visible",
    "detail": "a detail shot away from the face - hands, an instrument, a surface - moving with the beat",
}
CHORUS = ("припев", "chorus", "refrain", "hook", "chorus:", "припев:")
_LT = re.compile(r"^\[(\d{1,2}):(\d{1,2}(?:\.\d+)?)\]\s*(.*)$")
_LS = re.compile(r"^\[(.+?)\]$")


def parse_lyrics(text, seconds, words=None, meta=None):
    """Строки песни по времени: [(start, end, line, section)].

    Метка вида `[1:05]` задаёт начало строки, `[Припев]` (не время) переключает раздел.
    Если переданы метки слов Whisper, строки без метки времени получают границы из аудио: строка
    сопоставляется с распознанными словами (`song_split.align_lines`), а не делится ровно по всей песне.
    Введённый текст не переписывается; явные метки `[m:ss]` главнее выравнивания. `meta` — список для UI:
    там достоверность каждой строки и флаг неоднозначного сопоставления.
    """
    total = max(0.1, float(seconds))
    rows, section = [], ""
    for raw in str(text or "").splitlines():
        s = raw.strip()
        if not s:
            continue
        m = _LT.match(s)
        if m:                                              # «[1:05] текст» — метка времени и, если есть, строка
            at = int(m.group(1)) * 60 + float(m.group(2))
            rest = (m.group(3) or "").strip()
            rows.append([at, rest or None, section, None] if rest else [at, None, section, None])
            continue
        m = _LS.match(s)
        if m and not any(ch.isdigit() for ch in m.group(1)):
            section = m.group(1).strip()
            continue
        rows.append([None, s, section, None])
    pending = [r for r in rows if r[1] is None]              # метка без текста: время для следующей строки
    if pending:
        for i, r in enumerate(rows):
            if r[1] is None and i + 1 < len(rows) and rows[i + 1][1] is not None and rows[i + 1][0] is None:
                rows[i + 1][0] = r[0]
        rows = [r for r in rows if r[1] is not None]
    if not rows:
        return []
    aligned = None
    if words:
        aligned = song_split.align_lines([(r[1], r[2]) for r in rows], words)
        for i, r in enumerate(rows):
            a = aligned[i]
            if r[0] is None and a["start"] is not None and not a["ambiguous"]:
                r[0] = a["start"]
        if meta is not None:
            meta[:] = aligned
    if all(r[0] is None for r in rows):                    # меток нет — делим время ровно
        step = total / len(rows)
        for i, r in enumerate(rows):
            r[0] = i * step
    else:                                                  # между метками — по числу строк
        known = [i for i, r in enumerate(rows) if r[0] is not None]
        for k, i in enumerate(known):
            lo = rows[i][0]
            hi = rows[known[k + 1]][0] if k + 1 < len(known) else total
            gap = [j for j in range(i + 1, (known[k + 1] if k + 1 < len(known) else len(rows)))]
            if not gap:
                continue
            step = (hi - lo) / (len(gap) + 1)
            for n, j in enumerate(gap, 1):
                rows[j][0] = lo + step * n
        for r in rows:                                     # строки до первой метки
            if r[0] is None:
                r[0] = 0.0
    out = []
    for i, r in enumerate(rows):
        nxt = rows[i + 1][0] if i + 1 < len(rows) else total
        out.append((max(0.0, min(float(r[0]), total)), max(0.0, min(float(nxt), total)), r[1], r[2]))
    return out


def song_shots(beats, lyrics):
    """Тип плана на отрезок: по припеву — лицо крупно, иначе чередование; два одинаковых плана рядом не стоят."""
    chorus = [any(w in str(sec).lower() for w in CHORUS) for _, _, _, sec in lyrics] or []
    pool = ("medium", "wide", "detail")
    shots, k, prev = [], 0, ""
    for b in beats:
        lo, hi = b["start_frame"] / core.FPS, (b["start_frame"] + b["new_frames"]) / core.FPS
        secs = {str(sec).lower() for st, en, _, sec in lyrics if en > lo and st < hi}
        want = "close" if any(any(w in s for w in CHORUS) for s in secs) else pool[k % len(pool)]
        if not any(any(w in s for w in CHORUS) for s in secs):
            k += 1
        if want == prev == "close":                        # два крупных подряд в припеве — берём средний
            want = "medium"
        elif want == prev:
            k += 1
            want = pool[k % len(pool)]
        shots.append(want)
        prev = want
    return shots, [any(any(w in str(sec).lower() for w in CHORUS)
                       for st, en, _, sec in lyrics if en > b["start_frame"] / core.FPS
                       and st < (b["start_frame"] + b["new_frames"]) / core.FPS)
                   for b in beats]


def lines_for(beat, lyrics):
    """Строки, которые начинаются в этом отрезке: строка живёт в одном отрезке, а не во всех, куда попала."""
    lo, hi = beat["start_frame"] / core.FPS, (beat["start_frame"] + beat["new_frames"]) / core.FPS
    return [{"t": song_split.local_time(st, beat), "text": line}
            for st, en, line, _ in lyrics if lo <= st < hi]


def stamp_lyrics(text, seconds, words=None):
    """Проставить в тексте песни время строк, найденное Whisper («[1:05.20] строка»).

    Текст строк не меняется, добавляется только метка в начале — дальше `parse_lyrics` читает её
    как обычное время и не нуждается в повторном выравнивании.
    """
    meta = []
    parse_lyrics(text, seconds, words=words or [], meta=meta)
    by_line = {}
    for row in meta or []:
        if not isinstance(row, dict):
            continue
        by_line.setdefault(str(row.get("line") or "").strip(), []).append(row)
    out, weak, used = [], [], 0
    for raw in str(text or "").splitlines():
        s = raw.rstrip()
        body = s.strip()
        if not body or _LT.match(body) or (_LS.match(body) and not any(ch.isdigit() for ch in _LS.match(body).group(1))):
            out.append(s)                                  # раздел или пустая строка остаются как были
            continue
        rows = by_line.get(body) or []
        row = rows.pop(0) if rows else None
        start = float((row or {}).get("start") or -1)
        if start < 0:
            out.append(s)
            continue
        stamp = "[%d:%05.2f]" % (int(start // 60), start % 60)
        out.append(stamp + " " + body)
        used += 1
        if (row or {}).get("ambiguous") or float((row or {}).get("confidence") or 1) < 0.5:
            weak.append(body)
    return {"text": "\n".join(out), "lines": meta or [], "stamped": used, "weak": weak}


def plan_song(idea, seconds, lyrics="", w=1344, h=768, split_mode="time",
              min_pause=0.35, word_timestamps=None, manual_breaks=None,
              link_mode="mixed", **kw):
    """Музыкальная серия: границы H3 по паузам между словами, либо прежняя сетка времени."""
    plan = plan_beats(idea, seconds, w=w, h=h, exact_frames=int(round(float(seconds) * core.FPS)), **kw)
    words = song_split.clean_words(word_timestamps, plan["seconds"])
    warnings = []
    min_pause = max(0.2, min(2.0, float(min_pause)))
    if split_mode == "vocal" or manual_breaks is not None:
        if not words:
            warnings.append("Нет подтверждённых временных меток слов: используйте локальную модель "
                            "faster-whisper или проверьте стыки вручную.")
        base = plan["beats"]
        total_blocks = sum(b["blocks"] for b in base)
        blocks = song_split.choose_blocks(total_blocks, len(base), plan["limit_blocks"],
                                          min(BEAT_MIN_BLOCKS, total_blocks), words,
                                          min_pause=min_pause, manual=manual_breaks)
        cursor = 0
        for i, (b, count) in enumerate(zip(base, blocks)):
            boundary = cursor * 17 / core.FPS
            seam = song_split.gap_at(words, boundary, min_pause) if i else None
            fresh = bool(i and link_mode == "cut")
            if i and link_mode == "mixed":
                fresh = bool((not words and plan["cut_every"] and i % plan["cut_every"] == 0)
                             or (seam["safe"] and
                                 ((plan["cut_every"] and i % plan["cut_every"] == 0)
                                  or seam["gap"] >= 1.2)))
            if i and link_mode == "extend":
                fresh = False
            overlap = core.overlap_frames(plan["overlap_blocks"]) if (
                i and not fresh and plan["overlap_blocks"]) else 0
            b.update({"blocks": count, "start_frame": cursor * 17, "new_frames": count * 17,
                      "frames": count * 17 + (overlap if overlap else 5),
                      "overlap": overlap, "overlap_blocks": plan["overlap_blocks"]
                      if i and not fresh else 0, "new_scene": fresh,
                      "link": "cut" if i == 0 or fresh else "extend",
                      "seconds": round(count * 17 / core.FPS, 3)})
            b["tokens"] = _tokens_for(b["frames"], w, h, kw.get("ref_images", 0),
                                       kw.get("ref_video_frames", 0), kw.get("cards", ()))
            if i:
                b["seam"] = {"at": round(boundary, 3), **seam,
                             "manual": manual_breaks is not None}
                if not seam["safe"]:
                    warnings.append(f"Стык {i + 1} ({boundary:.2f} с): {seam['reason']}. "
                                    "Проверьте слова и при необходимости измените план.")
            cursor += count
        plan["over_budget"] = [b["index"] for b in base if b["tokens"] > plan["budget"]]
    elif split_mode != "time":
        raise ValueError("Серия: неизвестный режим разбиения")
    align_meta = []
    lines = parse_lyrics(lyrics, plan["seconds"], words=words or None, meta=align_meta)
    shots, chorus = song_shots(plan["beats"], lines)
    for b, shot in zip(plan["beats"], shots):
        b["shot"] = shot
        b["lyrics"] = lines_for(b, lines)
    plan["song"] = {"seconds": plan["seconds"], "lines": len(lines),
                    "sections": sorted({sec for _, _, _, sec in lines if sec}),
                    "chorus_beats": [b["index"] for b, c in zip(plan["beats"], chorus) if c],
                    "split_mode": split_mode, "min_pause": min_pause,
                    "link_mode": link_mode, "word_count": len(words), "warnings": warnings,
                    # достоверность выравнивания строк: UI показывает «проверьте» на неоднозначных
                    "lines_alignment": [{k: a.get(k) for k in ("line", "start", "end", "confidence", "ambiguous")}
                                        for a in align_meta],
                    "alignment_weak": [a["line"] for a in align_meta if a.get("ambiguous")]}
    return plan


SONG_RULES = """
SONG MODE (this film is a music clip under a FIXED audio track):
- The sound is already recorded and locked to the timeline: never invent another song, another singer or a
  different voice. In overall_soundscape only describe what the room adds on top (breath, cloth, room tone);
  non_diegetic_music is N/A - the track itself is the music.
- The performer sings: the mouth moves with the words of this segment, the lips are visible whenever the framing
  allows it, the body rides the beat instead of a walk-on. Never write that the person speaks the line.
- The framing of this segment is FIXED by the plan below: honour it, do not change the shot type mid-segment.
- Song language in the shot: {song_lang}.
- Lines sung in this segment, with their local time (write them into the action as they are, do not translate):
{song_lines}
"""

CONTRACT = """You are a film director and scene writer. Write vivid, concrete English MiniMax H3
REF2VA prompts from the user's IDEA. A continuing segment must flow naturally from the previous one;
a segment marked NEW SCENE may start a different camera view or location. Follow the pack's Long Take
rules (forge_data/styles/minimax_h3_long_take.json) within each continuous scene.

CREATIVE PRIORITY (instructions for you, never text to put into the finished prompt):
- Treat the user's idea as the story, not a list of keywords. Preserve the intended action, place, tone,
  relationships and reference identity. Never invent unrelated people, props, dialogue or plot twists.
- Each scene needs a clear visual purpose and 2-3 connected, filmable moments: a specific physical action,
  a visible response or change, and a natural next action. Say WHO does WHAT, with which hand or object,
  WHERE, and how the motion develops. Describe cause and effect instead of repeating the premise.
- A brief idea is an invitation to develop plausible details of the SAME activity, not to repeat the same
  action in every segment. Progress from beginning to consequence; introduce no unmotivated spectacle.
- Make the environment feel lived-in when appropriate: small believable background movements, changing
  reflections, wind or light. Background activity must never steal focus or alter a reference location.
- Give the camera a useful position and at most one motivated move per segment; describe what it reveals
  rather than naming filming equipment. Keep full movement visible where the action demands it.
- Write only what a camera or microphone can record. Do not narrate the writing process or mention
  a prompt, a segment number, the user, the AI, H3, Ref2VA, tokens, frames, FPS, overlap, seed, LoRA,
  latents, settings, model parameters or compliance with rules.
- Never copy instructions into the result. Avoid boilerplate such as "this is a continuous film",
  "the video opens", "the camera holds exactly the position, height and distance", "no new objects
  enter the frame" or "the person keeps moving at exactly the same pace". Instead write a short,
  natural observation of the actual ongoing action, showing how the subject physically continues.
- Keep the required section headings, <Subject N>/<Picture N> labels, [Shot 1] and
  [reference generation] marker: they are syntax, not prose. Keep the scene-specific prose concise.

{answer}

Write these H3 sections in order; omit retention_analysis only when no reference label is connected:
subject_definitions:   <Subject 1> - who is in the shot and where their appearance comes from.
summary:               [reference generation] one paragraph: what happens in this segment and how it ends.
retention_analysis:    one line per label that has a role.
detailed_description:  the shot; it starts with a [Shot 1] line, then the action over time.
overall_soundscape:    diegetic sound only.
non_diegetic_music:    N/A when there is none.
Write the whole prompt in English: the idea may be given in another language, translate it yourself.

Chain rules (this segment is joined to the previous one through its last frames, which is why they exist):
1. Describe ONLY your own segment ({seconds} s, {new_frames} frames). Never retell the earlier parts.
2. Segments in the series: {count}. This segment's link: {link_hint}.
3. The join lands on a boring mid-action moment (mid-step, mid-climb, mid-stroke): the only possible next frame
   there is "keep going". Never join on a door, a threshold, an arrival, sitting down or the middle of a sentence.
4. A whole transition lives inside one segment: reaching it, opening it and stepping through all happen there.
5. Show the destination before travelling to it, and give the travel real screen time.
6. Keep camera framing continuous across an extend join; complete any camera move inside one segment.
   A deliberately NEW SCENE may establish a different camera position, angle or location.
7. 2-3 beats per 10 seconds. Something must keep developing - light, weather, what a beam reveals: identical
   scenery reads as copy-paste. No first-person POV when a person is in the shot.
8. Never use the word cut in any form, not even "no cut": an H3 prompt has no edit cuts.
9. Exactly one [Shot 1] line. Timestamps are local to the segment and start at 00:00.000. In a continuing
   segment write them 0.92 s earlier (its first ~22 frames come from the previous segment and are trimmed on
   assembly): a beat meant for T seconds goes at T + 0.92.
10. The last line of every segment except the final one states what the subject is still doing when it ends.
11. A continuing segment opens with a continuation block covering the first ~3 seconds: ZERO new scenery nouns.
    Show the same ongoing physical action, position, light and camera view with one small visible movement
    (a step, breath or weight shift), then develop the next action. Do not copy this rule or recite negatives
    about objects entering, light changing or the camera being locked.
12. Style, subjects, location and light are written identically in every segment; only the action changes.
13. Speech: short lines of 7-9 words, about one every 2.5 s, formatted
    At 00:04.700: [speaking, Russian, <voice>] "Stairs. Let's go up." with the exact words of the spoken
    language inside <d>[Russian] What is next?</d>. One speaker (S1). Without speech, never mention speech.
14. Sound: overall_soundscape is diegetic only. Music: non_diegetic_music: N/A unless the idea needs music.
"""


ANSWER_JSON = ('Answer with STRICT JSON and nothing else: {"title": "...", "logline": "...", "segments": '
               '[{"prompt": "...", "note": "..."}, ...]}\n'
               'Exactly {count} items in segments, in the same order as the segments below.')

ANSWER_TEXT = ("Answer with the FINISHED PROMPT ONLY, as plain text: no JSON, no Markdown fences, no preface, "
               "no commentary - just the prompt exactly as it would be pasted into this segment's prompt field.\n"
               "Use exactly this skeleton, in this order, fill every section and keep the section names:\n"
               "subject_definitions:\n<Subject 1> is ...\n"
               "summary:\n[reference generation] ...\n"
               "retention_analysis:   <Subject 1> (appears in [Shot 1]): fully_preserved - ...   "
               "(include this section and line only when this segment really has reference labels, "
               "otherwise omit the section entirely)\n"
               "detailed_description:\n[Shot 1] ...\n"
               "overall_soundscape:\n...\n"
               "non_diegetic_music:\nN/A")


def writer_messages(idea, plan, style="", refs=(), language="ru", extra="", only=None, previous_prompt="",
                    song=None):
    """Задание писателю: идея + посчитанные отрезки + наш контракт формата.

    `only` — писать промт одного отрезка (индекс): так длинная серия не зависит от одного длинного ответа,
    а сбой модели стоит одного отрезка, а не всей серии.
    """
    beats = plan["beats"]
    lines = [f"Идея: {plan['idea'] or idea}",
             f"Всего времени: {plan['seconds']:.1f} с на {len(beats)} отрезков (склейка встык или продолжение)."]
    if style:
        lines.append(f"Стиль/мир (одинаковый для всех отрезков): {style}")
    for r in refs or ():
        lines.append(f"Есть референс: {r}")
    if language and language != "ru":
        lines.append(f"Язык речи в кадре: {language}")
    lines.append("Отрезки:")
    for b in beats:
        if b.get("new_scene"):
            link = "НОВАЯ СЦЕНА: смена плана, продолжения нет (перекрытие 0)"
        else:
            link = ("продолжение предыдущего (перекрытие {0} кадр.)".format(b["overlap"]) if b["overlap"]
                    else "начало ролика, жёсткий старт")
        lines.append(f"  {b['index'] + 1}. {b['seconds']:.1f} с ({b['new_frames']} новых кадров, {b['frames']} всего), "
                     f"роль: {b['role']}, связь: {link}")
        if song:
            lines.append(f"    кадр: {b.get('shot', 'medium')} — {SHOT_TEXT.get(b.get('shot'), SHOT_TEXT['medium'])}")
            for ln in b.get("lyrics") or []:
                lines.append(f"    поёт на {ln['t']:.2f} с: {ln['text']}")
    fresh = [b["index"] + 1 for b in beats if b.get("new_scene")]
    if fresh and only is None:
        lines.append("Новые сцены начинаются с отрезков: {0}. На них не действуют правила продолжения — "
                     "камера и место могут быть другими, перекрытия нет.".format(", ".join(map(str, fresh))))
    elif fresh and only is not None and beats[only].get("new_scene"):
        lines.append("Этот отрезок начинает новую сцену: место и ракурс могут отличаться от предыдущего отрезка, "
                     "блока продолжения в начале нет, но стиль, персонажи и свет те же.")
    if extra:
        lines.append(f"Дополнительно: {extra}")
    # no str.format here: the contract itself shows a JSON object, so its braces are not placeholders
    head = (CONTRACT.replace("{answer}", ANSWER_TEXT if only is not None else ANSWER_JSON)
            .replace("{count}", "1" if only is not None else str(len(beats)))
            .replace("{seconds}", f"{beats[only]['seconds']:.1f}" if only is not None
                     else " / ".join(f"{b['seconds']:.1f}" for b in beats))
            .replace("{new_frames}", str(beats[only]["new_frames"]) if only is not None
                     else " / ".join(str(b["new_frames"]) for b in beats))
            .replace("{link_hint}", ("НОВАЯ СЦЕНА - смена плана, не продолжение"
                                     if only is not None and beats[only].get("new_scene")
                                     else "продолжение") if len(beats) > 1 else "начало"))
    if song:
        mine = beats[only]["lyrics"] if only is not None else [ln for b in beats for ln in (b.get("lyrics") or [])]
        sung = "\n".join(f"  {ln['t']:.2f} s - {ln['text']}" for ln in mine) or "  (no words in this segment: the " \
               "track is instrumental here, sing nothing, keep the lips still)"
        head += "\n" + (SONG_RULES.replace("{song_lang}", str(song.get("lang") or "the language of the track"))
                         .replace("{song_lines}", sung))
    if only is not None:
        head += f"\n\nWrite SEGMENT {only + 1} of {len(beats)} ONLY."
        slices = _idea_beats(plan["idea"] or idea, len(beats))
        mine = slices[only]
        lines = [f"This is segment {only + 1} of {len(beats)}.", f"Your part of the idea (this one only): {mine}"]
        if only == 0:
            lines.append("Scene direction: establish the situation with a visible action and immediate reaction, "
                         "not an introductory explanation.")
        elif only == len(beats) - 1:
            lines.append("Scene direction: bring the established action to a visible, believable consequence "
                         "or resting point, without adding a surprise ending.")
        else:
            lines.append("Scene direction: develop the action through a distinct physical step and its visible "
                         "consequence; leave the next action naturally possible.")
        if only and mine == slices[only - 1]:
            lines.append("The idea is brief and this outline repeats. Do NOT replay the earlier moment: show "
                         "a plausible NEXT phase of the same activity, without inventing a new plot.")
        if only + 1 < len(slices):
            lines.append(f"Next part of the idea - hand the action over to it at the end, do not play its events "
                         f"now: {slices[only + 1]}")
        if beats[only].get("link") == "extend":
            if previous_prompt:
                lines.append("Previous segment's prompt - FOR CONTINUITY ONLY: use its final action, identity, "
                             "location, lighting and camera view as context, but do not quote its instructions "
                             "or repeat its events.")
                lines.append(previous_prompt)
            else:
                lines.append("CONTINUATION segment: resume the already moving subject from the preceding scene. "
                             "Do not describe a fresh opening, change the camera or add new scenery at the join.")
        elif only == 0:
            lines.append("This is the OPENING segment: establish the visible situation through action; "
                         "do not start by explaining the film or the prompt.")
        else:
            lines.append("NEW SCENE: establish its own opening action and camera view, preserving the "
                         "recurring character and world without pretending the last shot continues.")
        lines += [f"Whole series for context only (do not write it): {plan['idea'] or idea}"]
    return [{"role": "system", "content": head},
            {"role": "user", "content": "\n".join(lines)}]


# Правила промта H3 (forge_data/prompts/portable-prompt.md): их обязан соблюдать и писатель, и шаблон.
PROMPT_SECTIONS = ("subject_definitions:", "summary:", "retention_analysis:", "detailed_description:",
                   "overall_soundscape:", "non_diegetic_music:")
REQUIRED_SECTIONS = ("subject_definitions:", "summary:", "detailed_description:", "non_diegetic_music:")
META_PHRASES = ("part 1 of", "part 2 of", "part 3 of", "this shot is part", "this part opens the film",
                "this part ends the film", "the target video presents", "this segment", "previous segment",
                "next segment", "the prompt", "this prompt", "token budget", "overlap blocks",
                "latent frames", "model parameters", "as requested", "the user asked",
                "comfyui", "ref2va", "the model generates")


def _section_body(text, header):
    """Текст секции до следующей известной секции."""
    lines = str(text or "").splitlines()
    try:
        start = next(i for i, line in enumerate(lines) if line.strip() == header)
    except StopIteration:
        return ""
    body = []
    for line in lines[start + 1:]:
        if line.strip() in PROMPT_SECTIONS:
            break
        body.append(line)
    return "\n".join(body).strip()


CONTINUATION_MARKERS = ("already in progress", "opens already", "mid-stride", "mid-step", "mid-climb",
                        "mid-action", "mid-motion", "in the middle of", "continues the previous",
                        "continuing from", "the same pace", "same position, height and distance")


def check_prompt_rules(prompt, continuation=False):
    """Список нарушений правил H3 (пусто — промт годится).

    Правила: язык, секции и их порядок, тип задачи, `[Shot 1]`, отсутствие слова cut; у продолжающего отрезка —
    блок продолжения в начале описания.
    """
    text = str(prompt or "")
    if not text.strip():
        return ["промт пустой"]
    bad = []
    if _NON_EN.search(text):
        bad.append("в промте текст не на английском (правило 1a: промт H3 пишется целиком по-английски)")
    order = [line.strip() for line in text.splitlines() if line.strip() in PROMPT_SECTIONS]
    for need in REQUIRED_SECTIONS:
        if need not in order:
            bad.append(f"нет секции {need.rstrip(':')}")
    if order != [s for s in PROMPT_SECTIONS if s in order]:
        bad.append("секции идут не по порядку: " + " → ".join(s.rstrip(":") for s in PROMPT_SECTIONS))
    if "summary:" in order:
        body = _section_body(text, "summary:")
        if not body.startswith("["):
            bad.append("summary должен начинаться с типа задачи в квадратных скобках, например "
                       "[reference generation]")
    if "[Shot 1]" not in text:
        bad.append("описание кадра должно начинаться со строки [Shot 1]")
    if "non_diegetic_music:" in order and not _section_body(text, "non_diegetic_music:"):
        bad.append("пустая строка non_diegetic_music — для ролика без музыки напиши N/A")
    low = text.lower()
    for phrase in META_PHRASES:
        if phrase in low:
            bad.append(f"служебная фраза в описании кадра: «{phrase}»")
    if re.search(r"\bcut\b|\bcuts\b|\bcutting\b", low):
        bad.append("в промте есть слово cut, а монтажных склеек в промте H3 нет (правило 8)")
    if re.search(r"\b\d+\s*(?:fps|tokens?)\b|17k\s*\+\s*5", low):
        bad.append("в описании есть технические параметры генерации вместо видимого действия")
    if continuation and not any(marker in low for marker in CONTINUATION_MARKERS):
        bad.append("продолжающий отрезок без блока продолжения: первые ~3 секунды — только продолжение "
                   "уже идущего кадра, без новых предметов и смены света (правило 11)")
    return bad


def _objects(text):
    """Все сбалансированные {...} из текста (строки в кавычках не мешают)."""
    out, depth, start, in_str, esc = [], 0, None, False, False
    for i, ch in enumerate(str(text)):
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch == "{":
            if depth == 0:
                start = i
            depth += 1
        elif ch == "}":
            if depth:
                depth -= 1
            if depth == 0 and start is not None:
                out.append(str(text)[start:i + 1])
                start = None
    return out


# закрывающий тег бывает и без «>» (модель обрывает его) — отсюда \s*>* 
THINK_RE = re.compile(r"<think\b[^>]*>.*?</think\s*>*|```think.*?```", re.I | re.S)


def strip_thinking(text):
    """Убрать блок размышлений и служебную обвязку вокруг промта (приём LongForge: модель кладёт ответ в think)."""
    out = THINK_RE.sub("", str(text or ""))
    out = re.sub(r"^\s*(?:вот|here(?:'s| is)|ок|okay)[^\n]{0,80}:\s*", "", out, flags=re.I)
    return out.strip()


def _json_block(text):
    """Достать JSON из ответа модели: чистый, в ```-блоке или в окружении текста.

    Если объектов несколько (модель рассуждала и писала черновики), берём ПОСЛЕДНИЙ разобравшийся:
    готовый ответ стоит в конце, а не в начале размышлений.
    """
    raw = str(text or "").strip()
    fence = re.search(r"```(?:json)?\s*(.+?)```", raw, re.S)
    if fence:
        raw = fence.group(1).strip()
    try:
        return json.loads(raw)
    except ValueError:
        pass
    for candidate in reversed(_objects(raw)):
        try:
            return json.loads(candidate)
        except ValueError:
            continue
    return None      # не JSON: решение принимает parse_answer (ответ текстом годится для одного отрезка)


def parse_answer(text, plan, expect=None, index=None, continuation=False):
    """Ответ писателя → проверенные промты (число отрезков должно совпасть с ожидаемым).

    `expect` — сколько элементов ждём (по умолчанию все отрезки), `index` — чей это промт, когда пишут по одному.
    """
    data = _json_block(strip_thinking(text))
    segs = data.get("segments") if isinstance(data, dict) else data
    if not isinstance(segs, list):
        if index is not None:
            # пишем один отрезок: годится и ответ готовым текстом — JSON тут не обязателен
            plain = re.sub(r"```[a-zA-Z]*", "", strip_thinking(text)).strip().strip("`").strip()
            segs = [{"prompt": plain, "note": ""}] if plain else []
        if not isinstance(segs, list) or not segs:
            raise ValueError("Писатель вернул не JSON — нужен объект с segments")
    want = int(expect if expect is not None else len(plan["beats"]))
    if len(segs) != want:
        raise ValueError(f"Писатель вернул {len(segs)} отрезков вместо {want}")
    prompts = []
    for i, item in enumerate(segs):
        prompt = item.get("prompt") if isinstance(item, dict) else str(item)
        if not prompt or not str(prompt).strip():
            raise ValueError(f"Отрезок {i + 1} пришёл без промта")
        prompts.append(str(prompt).strip())
    out = []
    for i, (item, prompt) in enumerate(zip(segs, prompts)):
        idx = int(index) if index is not None else i
        cont = bool(plan["beats"][idx].get("overlap")) if 0 <= idx < len(plan["beats"]) else bool(continuation)
        broken = check_prompt_rules(prompt, continuation=cont)
        if broken:
            raise ValueError(f"Писатель нарушил правила промта H3 (отрезок {i + 1}): " + "; ".join(broken[:4]))
        out.append({"index": int(index) if index is not None else i, "prompt": prompt,
                    "note": str((item.get("note") if isinstance(item, dict) else "") or "").strip()})
    return {"title": str(data.get("title") or "") if isinstance(data, dict) else "",
            "logline": str(data.get("logline") or "") if isinstance(data, dict) else "",
            "segments": out}


_BULLET_RE = re.compile(r"^\s*(?:[-*•–]|\d+[.)])\s*")
_CJK_RE = re.compile(r"[\u3000-\u9fff\uac00-\ud7af]")          # иероглифы = размышления модели, не промт
_META_HINTS = ("концепц", "промпт:", "промт:", "prompt:", "let me", "thinking", "вариант", "идея:",
               "задание", "инструкц", "сегмент", "отрезок", "итог", "итак", "сначала", "нужно",
               "此处", "因此", "首先", "总结", "构思", "根据", "用俄语")

_STRICT_NOTE = ("Важно: ответь ТОЛЬКО JSON-объектом по контракту выше — без пояснений, списков, "
                "размышлений и посторонних языков. Каждый промт пиши ЦЕЛИКОМ по-английски (переведи идею сам), "
                "одной строкой в поле prompt.")
_STRICT_TEXT_NOTE = ("Важно: ответь ТОЛЬКО готовым H3-промптом, без JSON, вступления, комментариев "
                     "и технических указаний. Опиши конкретные действия, видимые детали и естественный "
                     "переход; не вставляй слова о сегментах, токенах, настройках, модели и правилах.")


def clean_prompt_line(text):
    """Вытащить строку промта из болтливого ответа модели (пусто, если промта там нет).

    Дешёвые модели иногда отвечают рассуждением на другом языке или пустотой: такой ответ нельзя
    молча превращать в промт, но и терять годную строку не нужно — берём последнюю похожую на промт.
    """
    body = re.sub(r"```[a-zA-Z]*", "", str(text or ""))
    lines = []
    for raw in body.splitlines():
        line = _BULLET_RE.sub("", raw).strip().strip('"«»\'* ')
        if len(line) < 12 or _CJK_RE.search(line) or line[:1] in "{[<" or "\":" in line and '"' in line:
            continue
        low = line.lower()
        if low.endswith(":") or any(h in low[:24] for h in _META_HINTS):
            continue
        lines.append(line)
    return lines[-1] if lines else ""


def _idea_sentences(idea):
    """Идея → аккуратные предложения: шаблон не должен склеивать чужие строки в одну фразу."""
    text = " ".join(str(idea or "").split())
    if not text:
        return ["One continuous scene."]
    parts = [s.strip() for s in re.split(r"(?<=[.!?…])\s+", text) if s.strip()]
    out = []
    for s in parts:
        s = s[0].upper() + s[1:] if s else s
        out.append(s if s.endswith((".", "!", "?", "…")) else s + ".")
    return out


def _tidy_clause(text):
    """Кусок фразы → отдельное предложение: разделители не должны склеивать слова («кистью ставит»)."""
    line = " ".join(str(text or "").split()).strip(" ,;—–-")
    if not line:
        return ""
    line = line[0].upper() + line[1:]
    return line if line.endswith((".", "!", "?", "…")) else line + "."


def _idea_beats(idea, count):
    """Идея → ровно `count` частей, по одной на отрезок (одна и та же фраза дважды — плохой промт).

    Предложений обычно меньше, чем отрезков, поэтому самую длинную фразу дробим по `;`, `,` и ` — `
    (это черновик: аккуратный текст всё равно пишет человек или модель).
    """
    parts = _idea_sentences(idea)
    while len(parts) < count:
        cut, pieces = -1, []
        for i, part in enumerate(parts):
            split = [_tidy_clause(p) for p in re.split(r";\s*|\s+—\s+|,\s+(?=[а-яёa-z])", part) if p.strip()]
            if len(split) > 1 and len(split) > len(pieces):
                cut, pieces = i, split
        if cut < 0:
            break
        parts[cut:cut + 1] = pieces
    if not parts:
        parts = [""]
    while len(parts) < count:
        parts.append(parts[-1])                       # вырожденный случай: одна мысль на несколько отрезков
    if len(parts) > count:
        parts = parts[:count - 1] + [" ".join(parts[count - 1:])]
    return parts


SLICE_HINT = ("Each segment describes only its own beat of the idea, in its own words: the same action must "
              "never be repeated in two segments.")


_NON_EN = re.compile(r"[а-яё]", re.I)


def english_or_placeholder(text):
    """Промт H3 пишется по-английски. Идея на русском без модели не переводится — ставим место под перевод.

    Возвращает (строка для промта, нужен ли перевод): перевод нужен, когда в тексте есть кириллица.
    """
    line = " ".join(str(text or "").split()).strip()
    if not line:
        return "", False
    if _NON_EN.search(line):
        return "", True
    return line, False


def fallback_prompts(plan, style="", sound="", voice="", refs=(), song=None):
    """Шаблонный писатель: серия собирается без LLM (промты в формате H3, по отрезку на шаг).

    Промт собран как пресеты пака: `subject_definitions` → `summary` с `[reference generation]` →
    `retention_analysis` (только когда у отрезка есть референсы, иначе строка врёт о несуществующей
    картинке) → `detailed_description` со строкой `[Shot 1]` → `overall_soundscape` → `non_diegetic_music`.
    Каждый отрезок берёт свою часть идеи: повторять одно действие дважды — значит получить один и тот же
    кадр дважды. Это рыба, а не готовый промт; в `note` стоит пометка «шаблон».
    """
    beats = plan["beats"]
    sentences = _idea_sentences(plan["idea"])
    parts = _idea_beats(plan["idea"], len(beats))
    style_line, style_needs_en = english_or_placeholder(style or "")
    sound_line, sound_needs_en = english_or_placeholder(sound or "")
    voice_line, voice_needs_en = english_or_placeholder(voice or "")
    out = []
    for b in beats:
        i = b["index"]
        beat_text, needs_en = english_or_placeholder(parts[i])     # своя часть идеи у каждого отрезка
        if beat_text and not beat_text.endswith((".", "!", "?", "…")):
            beat_text += "."
        if needs_en:
            # перевода у шаблона нет: в промте — английское место под перевод, русский текст уходит в пометку
            beat_text = ("The central action unfolds through small, natural movements and a visible response.")
        # блок продолжения: первые ~3 секунды — только продолжение уже идущего кадра, без новых предметов
        shot_line = (" " + SHOT_TEXT.get(b.get("shot"), SHOT_TEXT["medium"]).capitalize() + ".") if song else ""
        sung = "; ".join(f"{ln['t']:.2f}s: {ln['text']}" for ln in (b.get("lyrics") or [])) if song else ""
        opening = ("[Shot 1] The action is already underway. A small weight shift and natural breath "
                   "carry the same movement forward while the light and viewpoint stay steady." if b["overlap"]
                   else "[Shot 1] The action begins in a clearly established place.")
        closing = ("The movement continues naturally toward its next phase." if i < len(beats) - 1
                   else "The action comes to a natural, unhurried finish.")
        lines = [
            "subject_definitions:",
            "<Subject 1> is the person described by the action, with a consistent face, hairstyle and clothing.",
            "summary:",
            f"[reference generation] {beat_text}",
        ]
        if refs:
            lines += ["retention_analysis:",
                      "<Subject 1> (appears in [Shot 1]): fully_preserved - face, hair and wardrobe follow the "
                      "reference exactly, with no change of hairstyle, clothing or accessories."]
        lines += [
            "detailed_description:",
            style_line or "Photorealistic live-action, natural light and believable physical movement.",
            f"{opening}{shot_line} {beat_text} {closing}",
            "overall_soundscape:",
            (song and ("The recorded track carries the sound: only the room adds breath, cloth and room tone on "
                       "top of it" + (f", the lips move with the words ({sung})" if sung else
                                      ", the track is instrumental here and the lips stay still"))) 
            or sound_line or "The quiet ambience of the room and the small sounds the action itself makes.",
            "non_diegetic_music:",
            "N/A",
        ]
        # имена из деталей, которые не удалось перенести на английский, остаются здесь, а не в промте
        notes = []
        if needs_en:
            notes.append("переведите идею на английский: " + parts[i])
        if style_needs_en:
            notes.append("стиль задан по-русски: " + str(style))
        if sound_needs_en:
            notes.append("звук задан по-русски: " + str(sound))
        if voice_needs_en:
            notes.append("речь задана по-русски: " + str(voice))
        draft = ("шаблон — " + "; ".join(notes)) if notes else \
            "шаблон — напишите свой текст или подключите модель в «Ассистенте»"
        out.append({"index": i, "prompt": "\n".join(lines), "note": draft})
    return {"title": " ".join(sentences)[:60], "logline": " ".join(sentences), "segments": out}


def write_series(plan, fetch=None, style="", refs=(), language="ru", extra="", sound="", allow_fallback=True,
                 only=None, previous_prompt="", song=None):
    """Промты для серии: писателем (если он есть) или шаблоном; при сбое писателя — шаблон и причина.

    `fetch(messages) -> текст ответа` — любая функция вызова модели, поэтому логика проверяется без LLM.
    `only` — писать промт одного отрезка: длинная серия не зависит от одного длинного ответа.
    """
    messages = writer_messages(plan["idea"], plan, style=style, refs=refs, language=language, extra=extra,
                               only=only, previous_prompt=previous_prompt, song=song)

    def template(index=None):
        full = fallback_prompts(plan, style=style, sound=sound, refs=refs, song=song)
        if index is None:
            return full
        one = next((s for s in full["segments"] if s["index"] == int(index)), None)
        return {"title": full["title"], "logline": full["logline"], "segments": [one] if one else []}

    if fetch is None:
        return {"written": template(only), "used": "template", "messages": messages}
    expect = 1 if only is not None else None
    strict = messages + [{"role": "user", "content":
                          _STRICT_TEXT_NOTE if only is not None else _STRICT_NOTE}]
    answer, error, attempts, last_exc = "", "", 0, None
    try:
        for attempt in (0, 1):
            attempts = attempt + 1
            answer = fetch(messages if attempt == 0 else strict)
            try:
                seg_plan = plan["beats"][int(only)] if only is not None else None
                cont = bool(seg_plan and seg_plan.get("overlap")) if seg_plan else False
                written = parse_answer(answer, plan, expect=expect, index=only, continuation=cont)
                out = {"written": written, "used": "llm", "messages": messages, "attempts": attempts}
                return {**out, **({"only": only} if only is not None else {})}
            except Exception as exc:
                error, last_exc = str(exc), exc
        raise last_exc if last_exc is not None else RuntimeError("Писатель не дал промтов")
    except Exception as exc:
        if not allow_fallback:
            raise
        fallback = template(only)
        fallback["error"] = str(exc)
        return {"written": fallback, "used": "template", "messages": messages, "error": str(exc), "attempts": attempts,
                **({"only": only} if only is not None else {})}


def _is_draft(segment):
    """Промт-рыба из шаблона (её можно заменить, а написанный моделью текст — нет)."""
    return str((segment or {}).get("note") or "").startswith("шаблон")


def build_project(plan, written, settings=None, name=None, existing=None, refs=None, assets=None,
                  cards=None, card_snaps=None, song=None):
    """Серия → обычный проект пака: отрезки со связью, перекрытием и промтами.

    `existing` — уже сохранённый проект этой же серии: если раскладка отрезков та же, а новый промт
    пришёл из шаблона, оставляем написанный ранее (моделью) промт — перепланирование не должно молча
    затирать чужой текст рыбой.
    """
    from . import h3s_library as lib
    prompt_items = {s["index"]: s for s in (written or {}).get("segments", [])}
    old = {i: seg for i, seg in enumerate((existing or {}).get("segments") or [])}
    same_layout = bool(old) and len(old) == len(plan["beats"]) and all(
        int(old[i].get("frames") or 0) == int(plan["beats"][i]["frames"]) for i in old)
    prompts = {}
    for i, item in prompt_items.items():
        kept = old.get(i) if same_layout else None
        # рыба из шаблона не имеет права затирать уже написанный текст при перепланировании
        if kept and _is_draft(item) and str(kept.get("prompt") or "").strip():
            prompts[i] = kept["prompt"]
        else:
            prompts[i] = item["prompt"]
    # Референсы серии: одни и те же ассеты на всех отрезках, чтобы метки <Picture N>/<Video N>
    # из промтов разрешались в каждом отрезке, а не только в первом.
    ref_ids = [str(r) for r in (refs or []) if str(r).strip()]
    # Персонажи-карточки: на отрезки идут ссылки (id/вес/вкл), а в проект — снимки из библиотеки.
    card_refs = core.normalize_card_refs([{"id": c} if isinstance(c, str) else c for c in (cards or [])])
    snaps = core.normalize_card_snaps(card_snaps or {})
    card_refs = [c for c in card_refs if not snaps or c["id"] in snaps]
    segments = []
    for b in plan["beats"]:
        segments.append({"id": f"s{b['index'] + 1}", "name": f"{b['index'] + 1}. {b['role']}",
                         "frames": int(b["frames"]), "prompt": prompts.get(b["index"], ""),
                         "link": str(b.get("link") or ("cut" if b["index"] == 0 else "extend")),
                         "overlap_blocks": int(b["overlap_blocks"]), "refs": list(ref_ids),
                         "cards": [dict(c) for c in card_refs]})
    wide = plan["width"] >= plan["height"]
    # Референсы указывают на ассеты исходного проекта: без их копии в новом проекте метки
    # <Picture N>/<Video N> не разрешались бы при генерации.
    wanted = {str(r) for r in ref_ids}
    keep_assets = [{k: a.get(k) for k in ("id", "name", "file", "subfolder", "type", "category")}
                   for a in (assets or []) if str(a.get("id")) in wanted]
    # трек песни тоже живёт в ассетах проекта: без него нормализация выбрасывает клип с дорожки
    if song and song.get("asset") and song.get("file"):
        keep_assets.append({"id": str(song["asset"]), "name": str(song.get("name") or song["file"]),
                            "file": str(song["file"]), "subfolder": str(song.get("subfolder") or ""),
                            "type": str(song.get("type") or "input"), "category": "audio",
                            "duration": float(song.get("seconds") or 0.0)})
    # Персонажи-карточки: на отрезки идут ссылки (id/вес/вкл), а в проект — снимки из библиотеки.
    # Снимок и есть то, чем пользуется генерация, поэтому файлы копировать не нужно.
    card_refs = core.normalize_card_refs([{"id": c} if isinstance(c, str) else c for c in (cards or [])])
    snaps = core.normalize_card_snaps(card_snaps or {}) if card_snaps else {}
    card_refs = [c for c in card_refs if not snaps or c["id"] in snaps]
    project = {"id": lib.clean_id(name or plan["idea"][:24] or "series"),
               "name": name or (written or {}).get("title") or plan["idea"][:60] or "Серия",
               "settings": dict(settings or {}), "segments": segments, "assets": keep_assets,
               "cards": {k: dict(v) for k, v in snaps.items()},
               # песня живёт на дорожке 0: звук зафиксирован в аудио-латентe, видео идёт за ним
               **({"audio": {"clips": [{"id": "a1", "asset": str(song["asset"]), "lane": 0, "start": 0.0,
                                        "in": 0.0, "length": float(song.get("seconds") or 0.0),
                                        "volume": 1.0, "fade_in": 0.0, "fade_out": 0.0}]}}
                  if song and song.get("asset") else {}),
               "stats": {"series": {"idea": plan["idea"], "logline": (written or {}).get("logline") or "",
                                    "beats": len(plan["beats"]), "seconds": plan["seconds"],
                                    "budget": plan["budget"]}},
               "run": {"operation": "full"}}
    project = core.normalize_project(project)
    project["settings"]["width"] = int(plan["width"])
    project["settings"]["height"] = int(plan["height"])
    project["settings"]["res_mode"] = "custom"
    project["settings"]["continuation_method"] = "overlap" if plan["overlap_blocks"] else "last_frame"
    project["settings"]["overlap_blocks"] = int(plan["overlap_blocks"])
    project["settings"]["continuity_ref"] = bool(plan["overlap_blocks"])
    project["settings"]["fps"] = core.FPS
    # Песня длиннее сетки H3: маркер конца режет фильм ровно по кадрам песни (30 с → 720 кадров),
    # последняя вокальная фраза остаётся внутри, а не обрывается на последнем блоке.
    film = int(plan.get("film_frames") or 0)
    total = sum(int(b["frames"]) for b in plan["beats"])
    if film and film < total:
        project["end"] = film
        project["end_mode"] = "fixed"
    return project


def save_target(name, lib):
    """Куда ложится серия: (id, существующий проект или None).

    Пересохранение одной и той же серии дописывает её проект, но только если это проект серии.
    Ручной проект с тем же именем не затирается — серия получает свободный id рядом.
    """
    pid = lib.clean_id(name) or "series"
    rec = lib.project_find(pid)
    if rec and not (rec.get("meta") or {}).get("series"):
        return lib.free_id(pid), None
    return pid, (rec or {}).get("project")


def total_new_frames(project):
    """Сколько всего кадров ролик играет (без перекрытий и без служебного первого кадра)."""
    out = 0
    for i, s in enumerate(project.get("segments") or []):
        o = int(s.get("overlap_blocks") or 0)
        out += int(s["frames"]) - (core.overlap_frames(o) if o else 5)
    return out
