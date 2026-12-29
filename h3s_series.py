"""Серия связанных отрезков из одной идеи: делим время ролика по бюджету токенов и пишем промты.

Пользователь даёт идею и длительность — модуль решает, на сколько отрезков их резать (обучаемый диапазон H3
124–362 кадра и бюджет токенов конкретной карты), как связать соседние отрезки (жёсткий стык или продолжение
с перекрытием) и в каком виде отдать задание модели-писателю. Промты пишет LLM, а если её нет — работает
шаблонный писатель, поэтому серию можно собрать и офлайн.

Вся арифметика кадров и токенов — наша (h3s_core + h3s_budget); форматы промтов — наш H3 Ref2VA.
"""
import json, math, re

from . import h3s_core as core
from . import h3s_staging as staging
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


_SECTION_LABEL = re.compile(r"^(?:verse|chorus|pre[ -]?chorus|post[ -]?chorus|bridge|intro|outro|refrain|hook|instrumental(?: break)?|interlude|breakdown|solo|couplet|\u043a\u0443\u043f\u043b\u0435\u0442|\u043f\u0440\u0438\u043f\u0435\u0432|\u043f\u0440\u0435\u043f\u0440\u0438\u043f\u0435\u0432|\u0431\u0440\u0438\u0434\u0436|\u0432\u0441\u0442\u0443\u043f\u043b\u0435\u043d\u0438\u0435|\u043f\u0440\u043e\u0438\u0433\u0440\u044b\u0448|\u0444\u0438\u043d\u0430\u043b|\u0430\u0443\u0442\u0440\u043e|\u0438\u043d\u0442\u0440\u043e)(?:\s*[-:#]?\s*(?:\d+|[IVX]+))?$",re.I)

def song_section_label(text):
    m=_LS.fullmatch(str(text or "").strip())
    return m.group(1).strip() if m and _SECTION_LABEL.fullmatch(m.group(1).strip()) else None

def vocal_lines(beat):
    rows=beat.get("timed_lyrics",beat.get("lyrics")) or []
    return [line for line in rows if not song_section_label(line.get("text")) and line.get("verified",True)]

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
            tag=song_section_label(rest)
            if tag:
                section=tag
                continue
            rows.append([at, rest or None, section, None] if rest else [at, None, section, None])
            continue
        m = _LS.match(s)
        if m and (song_section_label(s) or not any(ch.isdigit() for ch in m.group(1))):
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
    explicit=[r[0] is not None for r in rows]
    aligned=[{"line":r[1],"section":r[2],"start":None,"end":None,"confidence":0.0,"ambiguous":True,"word_indices":[]} for r in rows]
    if words:
        aligned = song_split.align_lines([(r[1], r[2]) for r in rows], words)
        for i, r in enumerate(rows):
            a = aligned[i]
            # Partial matches may jump to a later chorus; never turn them into precise vocal starts.
            if r[0] is None and a["start"] is not None and not a["ambiguous"] and a.get("word_indices"):
                r[0] = a["start"]
    if meta is not None:
        meta[:]=[dict(a,source="manual" if explicit[i] else "whisper" if rows[i][0] is not None else "estimated",
                     start=rows[i][0] if explicit[i] else a.get("start"))
                 for i,a in enumerate(aligned)]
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


def timed_lyric_fragments(lines,alignment,words,beats):
    """Split fully matched lines at actual word starts, without rewriting user text.
    Low-confidence or explicitly displaced lines remain whole and are flagged by alignment.
    """
    result=[]
    boundaries=[b["start_frame"]/core.FPS for b in beats[1:]]
    for i,(start,end,line,section) in enumerate(lines):
        aligned=alignment[i] if i<len(alignment) else {}
        ids=aligned.get("word_indices") or []
        tokens=str(line).split()
        if (len(ids)!=len(tokens) or not ids or
                abs(float(words[ids[0]]["start"])-start)>.5):
            result.append((start,end,line,section));continue
        groups=[]
        for token,j in zip(tokens,ids):
            w=words[j]
            if not groups or any(groups[-1][0]<t<=w["start"] for t in boundaries):
                groups.append([w["start"],w["end"],[token]])
            else:
                groups[-1][1]=w["end"];groups[-1][2].append(token)
        if len(groups)==1:result.append((start,end,line,section))
        else:result.extend((st,en," ".join(parts),section) for st,en,parts in groups)
    return result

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
        if not body or _LT.match(body) or (_LS.match(body) and (song_section_label(body) or not any(ch.isdigit() for ch in _LS.match(body).group(1)))):
            out.append(s)                                  # раздел или пустая строка остаются как были
            continue
        rows = by_line.get(body) or []
        row = rows.pop(0) if rows else None
        raw_start=(row or {}).get("start")
        if raw_start is None or row.get("source")!="whisper" or row.get("ambiguous"):
            out.append(s)
            weak.append(body)
            continue
        start=float(raw_start)
        if not 0<=start<float(seconds):
            out.append(s)
            weak.append(body)
            continue
        stamp = "[%d:%05.2f]" % (int(start // 60), start % 60)
        out.append(stamp + " " + body)
        used += 1
        if (row or {}).get("ambiguous") or float((row or {}).get("confidence") or 1) < 0.5:
            weak.append(body)
    return {"text": "\n".join(out), "lines": meta or [], "stamped": used, "weak": weak}


def refresh_song_timing(plan, lyrics, word_timestamps=None):
    """Refresh only vocal evidence; never change segment frames, cuts or story."""
    import copy
    plan=copy.deepcopy(plan)
    words=song_split.clean_words(word_timestamps,plan["seconds"])
    meta=[]
    lines=parse_lyrics(lyrics,plan["seconds"],words=words or None,meta=meta)
    audible=[];cursor=0
    for b in plan["beats"]:
        new=int(b["frames"])-int(b.get("overlap") or 0)
        audible.append(dict(b,start_frame=cursor,new_frames=new))
        cursor+=new
    verified=[];uncertain=[]
    for i,line in enumerate(lines):
        a=meta[i];st,en,body,section=line
        source=a.get("source")
        short=(i+1<len(lines) and lines[i+1][0]-st<.45 and len(body.split())>=3)
        if source in ("manual","whisper") and not (source=="manual" and short):
            verified.extend(timed_lyric_fragments([line],[a],words,audible))
        else:
            uncertain.append(body)
    for b,actual in zip(plan["beats"],audible):
        b["timed_lyrics"]=[dict(x,verified=True) for x in lines_for(actual,verified)]
        b["unverified_lyrics"]=[x["text"] for x in b.get("lyrics",[]) if x["text"] in uncertain]
    song=plan.setdefault("song",{})
    song["timing_version"]=2
    song["unverified_lyric_count"]=len(uncertain)
    if uncertain:
        warnings=song.setdefault("warnings",[])
        warning=f"Unverified lyric timing: {len(uncertain)} line(s). No estimated timestamps will be inserted into prompts. Review alignment or use audio-driven lip-sync."
        if warning not in warnings:warnings.append(warning)
    return plan


def plan_song(idea, seconds, lyrics="", w=1344, h=768, split_mode="time",
              min_pause=0.35, word_timestamps=None, manual_breaks=None,
              link_mode="mixed", adaptive=False, activity=None, rhythm=None, protect_seam_face=True, **kw):
    """Музыкальная серия: границы H3 по паузам между словами, либо прежняя сетка времени."""
    plan = plan_beats(idea, seconds, w=w, h=h, exact_frames=int(round(float(seconds) * core.FPS)), **kw)
    words = song_split.clean_words(word_timestamps, plan["seconds"])
    warnings = []
    min_pause = max(0.2, min(2.0, float(min_pause)))
    if split_mode == "vocal" or manual_breaks is not None:
        if not words:
            warnings.append("Нет подтверждённых временных меток слов: используйте локальную модель "
                            "faster-whisper или проверьте стыки вручную.")
        if activity:
            words_for_split = sorted(words + [{"start":float(a),"end":float(b),"word":"[vocal]"} for a,b in activity
                                                if 0 <= a < b <= plan["seconds"]], key=lambda w:w["start"])
        else:
            words_for_split = words
        base = plan["beats"]
        total_blocks = sum(b["blocks"] for b in base)
        blocks=None
        if adaptive and words and manual_breaks is None:
            def score(sizes):
                cursor=0; unsafe=0; gap_total=0
                for count in sizes[:-1]:
                    cursor+=count
                    seam=song_split.gap_at(words_for_split,cursor*17/core.FPS,min_pause)
                    unsafe+=not seam["safe"]
                    if seam["safe"]: gap_total+=min(3,seam["gap"])
                # Avoid gratuitous extra renders; keep requested count if equally safe.
                return unsafe, unsafe/max(1,len(sizes)-1), abs(len(sizes)-len(base)), len(sizes), -gap_total
            low=max(1,math.ceil(total_blocks/plan["limit_blocks"]),len(base)-4)
            high=min(len(base)+4,total_blocks//min(BEAT_MIN_BLOCKS,total_blocks))
            for n in range(low,high+1):
                try:
                    sizes=song_split.choose_blocks(total_blocks,n,plan["limit_blocks"],min(BEAT_MIN_BLOCKS,total_blocks),
                                                  words_for_split,min_pause=min_pause,rhythm=rhythm)
                except ValueError:
                    continue
                if blocks is None or score(sizes)<score(blocks):
                    blocks=sizes
            if blocks and len(blocks)!=len(base):
                base=[dict(base[min(i,len(base)-1)],index=i,
                           role=ROLES[round(i*(len(ROLES)-1)/max(1,len(blocks)-1))]) for i in range(len(blocks))]
                plan["beats"]=base
        if blocks is None:
            blocks=song_split.choose_blocks(total_blocks,len(base),plan["limit_blocks"],
                                          min(BEAT_MIN_BLOCKS,total_blocks),words_for_split,
                                          min_pause=min_pause,manual=manual_breaks,rhythm=rhythm)
        cursor = 0
        for i, (b, count) in enumerate(zip(base, blocks)):
            boundary = cursor * 17 / core.FPS
            seam = song_split.gap_at(words_for_split, boundary, min_pause) if i else None
            fresh = bool(i and link_mode == "cut")
            if i and link_mode == "mixed":
                # Zero explicitly means one continuous scene, not automatic cuts.
                # Vocal gaps still guide boundary placement, but cannot override zero.
                every = plan["cut_every"]
                fresh = bool(every and (
                    (not words and i % every == 0)
                    or (seam["safe"] and (i % every == 0 or seam["gap"] >= 1.2))))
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
    fragments=timed_lyric_fragments(lines,align_meta,words,plan["beats"])
    # Actual assembled frames include five extra visible frames at every fresh scene.
    # Preserve the planner grid for UI/seam optimization, but bind vocal times to real media.
    audible=[];cursor=0
    for b in plan["beats"]:
        new=int(b["frames"])-int(b.get("overlap") or 0)
        audible.append(dict(b,start_frame=cursor,new_frames=new))
        cursor+=new
    verified=[];uncertain=[]
    for i,line in enumerate(lines):
        a=align_meta[i] if i<len(align_meta) else {}
        st,en,body,section=line
        source=a.get("source")
        # Reject dense multi-word lines without matching word evidence. Explicit manual
        # timestamps still work for ordinary phrases; flag implausible compressed rows.
        short=(i+1<len(lines) and lines[i+1][0]-st<.45 and len(body.split())>=3)
        if source in ("manual","whisper") and not (source=="manual" and short):
            verified.extend(timed_lyric_fragments([line],[a],words,audible))
        else:
            uncertain.append(body)
    if uncertain:
        warnings.append(f"Unverified lyric timing: {len(uncertain)} line(s). No estimated timestamps will be inserted into prompts. Review alignment or use audio-driven lip-sync.")
    for b, shot, actual in zip(plan["beats"], shots,audible):
        b["shot"] = shot
        b["lyrics"] = lines_for(b, fragments)
        b["timed_lyrics"]=[dict(x,verified=True) for x in lines_for(actual,verified)]
        b["unverified_lyrics"]=[x["text"] for x in b["lyrics"] if x["text"] in uncertain]
        start=b["start_frame"]/core.FPS
        end=(b["start_frame"]+b["new_frames"])/core.FPS
        sections=[sec for st,en,_,sec in lines if sec and st<end and en>start]
        b["music_section"]=sections[0] if sections else "unknown"
        lo=b["start_frame"]/core.FPS
        hi=(b["start_frame"]+b["new_frames"])/core.FPS
        b["vocal_continuation"]=bool(any(w["start"]<lo<w["end"] for w in words))
        b["vocal_present"]=bool(any(w["start"]<hi and w["end"]>lo for w in words) or b["lyrics"])
        # Describe detected intervals, not a proof of silence between them.
        spans=[(max(lo,w["start"]),min(hi,w["end"])) for w in words if w["start"]<hi and w["end"]>lo]
        spans+= [(max(lo,float(x)),min(hi,float(y))) for x,y in (activity or []) if x<hi and y>lo and x<y]
        merged=[]
        for x,y in sorted(spans):
            if merged and x<=merged[-1][1]:merged[-1]=(merged[-1][0],max(y,merged[-1][1]))
            else:merged.append((x,y))
        b["vocal_analysis"]={"detected_seconds":round(sum(y-x for x,y in merged),2),
            "evidence":"detected_intervals" if merged else "provided_lyrics" if b["lyrics"] else "unknown",
            "section_source":"lyrics_annotation" if sections else "unknown"}
    plan["song"] = {"timing_version":2, "unverified_lyric_count":len(uncertain), "seconds": plan["seconds"], "lines": len(lines),
                    "sections": sorted({sec for _, _, _, sec in lines if sec}),
                    "chorus_beats": [b["index"] for b, c in zip(plan["beats"], chorus) if c],
                    "split_mode": split_mode, "min_pause": min_pause,
                    "link_mode": link_mode, "word_count": len(words), "warnings": warnings,
                    "adaptive":bool(adaptive), "rhythm":rhythm or {},
                    # достоверность выравнивания строк: UI показывает «проверьте» на неоднозначных
                    "lines_alignment": [{k: a.get(k) for k in ("line", "start", "end", "confidence", "ambiguous","source")}
                                        for a in align_meta],
                    "alignment_weak": list(dict.fromkeys(uncertain+[a["line"] for a in align_meta if a.get("ambiguous") and a.get("source")!="manual"]))}
    if protect_seam_face is False:
        plan["protect_seam_face"]=False
    for i,b in enumerate(plan["beats"]):
        if protect_seam_face is not False and (b.get("seam") or {}).get("safe") is False:
            b["seam"]["camera_style"]=seam_view(plan,i)
    return plan


PROTECTED_VIEWS={
    "rear":"rear three-quarter view",
    "hands":"tight view of the performer's hands and ongoing gesture, excluding the head",
    "feet":"low view of the performer's feet and rhythmic steps, excluding the head",
    "silhouette":"rear silhouette of the performer, with no visible facial outline",
}

def seam_view(plan,index):
    """One view per boundary; consecutive protected intervals share the rear view."""
    beats=plan["beats"]
    if not 0<index<len(beats):return "rear"
    def unsafe(i):
        return 0<i<len(beats) and (beats[i].get("seam") or {}).get("safe") is False
    b=beats[index]
    if b.get("link")=="extend" or unsafe(index-1) or unsafe(index+1):
        return "rear"
    return ("hands","feet","silhouette")[(index-1)%3]

def music_section_direction(section):
    # Explicit lyric headings, not guesses from elapsed time.
    key=str(section or "").casefold()
    if any(x in key for x in ("pre-chorus","prechorus","\u043f\u0440\u0435\u0434\u043f\u0440\u0438\u043f\u0435\u0432")):return "Build anticipation and increasing visual energy."
    if any(x in key for x in ("chorus","refrain","\u043f\u0440\u0438\u043f\u0435\u0432")):return "Return to the central visual motif with expressive rhythmic movement."
    if any(x in key for x in ("verse","\u043a\u0443\u043f\u043b\u0435\u0442")):return "Advance the story through clear concrete actions."
    if any(x in key for x in ("intro","\u0432\u0441\u0442\u0443\u043f\u043b\u0435\u043d\u0438\u0435")):return "Establish the performer, world and visual motif."
    if any(x in key for x in ("bridge","instrumental","solo","\u043f\u0440\u043e\u0438\u0433\u0440\u044b\u0448")):return "Develop a fresh visual motif and rhythmic movement; follow the actual audio."
    if any(x in key for x in ("outro","ending","\u0444\u0438\u043d\u0430\u043b")):return "Resolve the story and return to its central visual motif."
    return ""

def music_beat_context(plan,index):
    b=plan["beats"][index]
    r=(plan.get("song") or {}).get("rhythm") or {}
    lo=b["start_frame"]/core.FPS
    hi=lo+b["new_frames"]/core.FPS
    times=[round(float(t)-lo,2) for t in r.get("beats",[]) if isinstance(t,(int,float)) and lo<=t<hi]
    energy=r.get("energy") or {}
    step=energy.get("window_seconds")
    measured=[]
    if isinstance(step,(int,float)) and math.isfinite(step) and step>0:
        measured=[float(v) for i,v in enumerate(energy.get("relative_db") or []) if isinstance(v,(int,float)) and math.isfinite(v)
                  and i*step<hi and (i+1)*step>lo]
    return {"section":b.get("music_section","unknown"),"direction":music_section_direction(b.get("music_section")),
            "bpm":r.get("bpm") or None,"beat_times_new_action":times[:32],
            "relative_energy_db":round(sum(measured)/len(measured),1) if measured else None,
            "vocal_evidence":b.get("vocal_analysis") or {"evidence":"unknown"}}

def seam_camera_windows(plan,index,margin=.75):
    """Incoming seam belongs to this beat; outgoing seam belongs to the next.
    Local times include generation overlap, not just newly exported frames.
    A rear view conceals lips on both sides, including carried overlap frames.
    """
    if plan.get("protect_seam_face") is False:
        return []
    beats=plan["beats"]
    b=beats[index]
    overlap=float(b.get("overlap",0))/core.FPS
    boundary=(float(b["new_frames"])+float(b.get("overlap",0)))/core.FPS
    duration=float(b.get("frames",b["new_frames"]))/core.FPS
    def unsafe(seam):
        return isinstance(seam,dict) and seam.get("safe") is False
    windows=[]
    if index>0 and unsafe(b.get("seam")):
        windows.append(("incoming",0.,min(duration,max(overlap+margin,3.0 if b.get("link")=="extend" else margin)),b.get("link")=="extend"))
    if index+1<len(beats) and unsafe(beats[index+1].get("seam")):
        following=beats[index+1]
        carried=float(following.get("overlap",0))/core.FPS
        windows.append(("outgoing",max(0.,boundary-max(margin,carried)),duration,following.get("link")=="extend"))
    # Two protected joins: avoid a needless reveal and second camera move.
    if len(windows)==2:
        return [("throughout",0.,duration,windows[0][3])]
    return windows

def song_framing(plan,index):
    b=plan["beats"][index]
    windows=seam_camera_windows(plan,index)
    if windows:
        if windows[0][0]=="throughout":
            return "a steady rear three-quarter view of the performer, mouth and face fully hidden throughout"
        boundary=index if windows[0][0]=="incoming" else index+1
        style=(plan["beats"][boundary].get("seam") or {}).get("camera_style","rear")
        return "a continuous view of the performer with the timed "+PROTECTED_VIEWS.get(style,PROTECTED_VIEWS["rear"])+" taking priority; the face may be visible only outside that interval"
    return SHOT_TEXT.get(b.get("shot"),SHOT_TEXT["medium"])

def seam_camera_lines(plan,index):
    out=[]
    for side,start,end,continuous in seam_camera_windows(plan,index):
        boundary=index if side=="incoming" else index+1
        style=(plan["beats"][boundary].get("seam") or {}).get("camera_style","rear") if side!="throughout" else "rear"
        if continuous or side=="throughout":style="rear"
        if style in PROTECTED_VIEWS and style!="rear":
            view=PROTECTED_VIEWS[style]
            action=("Maintain this composition until the stated interval ends." if side=="incoming" else
                    "Reach this composition smoothly before the stated interval and hold it through the final frame.")
            out.append(f"From {start:.3f}s to {end:.3f}s: Use a {view}, with the face and mouth fully hidden. {action}")
        elif side=="throughout":
            out.append(f"From {start:.3f}s to {end:.3f}s: The singer is already in motion, seen from behind in a steady rear three-quarter view. The face and mouth remain fully hidden throughout; body movement follows the song.")
        elif side=="incoming":
            action=("The singer is already seen from behind in a rear three-quarter view, with the face and mouth fully hidden. "
                    "Maintain that view and ongoing body motion" if continuous else
                    "Frame the singer from behind in a rear three-quarter view, with the face and mouth fully hidden")
            out.append(f"From {start:.3f}s to {end:.3f}s: {action}; only afterwards may the camera reveal the face.")
        else:
            out.append(f"From {start:.3f}s to {end:.3f}s: The camera is behind the singer in a rear three-quarter view, "
                       "with the face and mouth fully hidden through the final frame. Reach this angle smoothly before the stated interval.")
    return out

def protect_song_prompt(prompt,plan,index):
    """Repair only deterministic song requirements, never invent missing scene content."""
    def strip_section_dialogue(match):
        body=re.sub(r"^<d\b[^>]*>|</d\s*>$","",match.group(),flags=re.I).strip()
        body=re.sub(r"^\[[^\]]+\]\s*","",body)
        return "" if song_section_label(body) else match.group()
    rows=[]
    for line in prompt.splitlines():
        fixed=_DIALOGUE_LITERAL.sub(strip_section_dialogue,line)
        if fixed!=line and re.fullmatch(r"\s*At [\d.]+s:\s*\[singing\]\s*\.?\s*",fixed,re.I):
            continue
        rows.append(fixed)
    prompt="\n".join(rows)
    order=[line.strip() for line in prompt.splitlines()]
    if "non_diegetic_music:" not in order:
        prompt=prompt.rstrip()+"\nnon_diegetic_music:\nN/A"
    # Music is already fixed; never request an extra generated score.
    rows=prompt.splitlines()
    if "non_diegetic_music:" in [x.strip() for x in rows]:
        pos=next(i for i,x in enumerate(rows) if x.strip()=="non_diegetic_music:")
        end=next((i for i in range(pos+1,len(rows)) if rows[i].strip() in PROMPT_SECTIONS),len(rows))
        rows[pos+1:end]=["N/A"]
        prompt="\n".join(rows)
    camera=seam_camera_lines(plan,index)
    if "detailed_description:" in [x.strip() for x in prompt.splitlines()]:
        rows=prompt.splitlines()
        start=next(i for i,x in enumerate(rows) if x.strip()=="detailed_description:")
        end=next((i for i in range(start+1,len(rows)) if rows[i].strip() in PROMPT_SECTIONS),len(rows))
        body=rows[start+1:end]
        body=[x for x in body if not (re.match(r"^From \d+\.\d{3}s to \d+\.\d{3}s: ",x)
            and ("mouth fully hidden" in x or "mouth remain fully hidden" in x)
            and any(view in x for view in PROTECTED_VIEWS.values()))]
        for line in camera:
            body=[x for x in body if x!=line]
        first=[x for x in camera if x.startswith("From 0.000s")]
        last=[x for x in camera if x not in first]
        shot=next((i for i,x in enumerate(body) if "[Shot 1]" in x),None)
        if shot is not None:
            body[shot+1:shot+1]=first
        else:
            body=first+body
        rows[start+1:end]=body+last
        prompt="\n".join(rows)
    return prompt


SONG_RULES = """
SONG MODE (this film is a music clip under a FIXED audio track):
- The sound is already recorded and locked to the timeline: never invent another song, another singer or a
  different voice. Keep the existing recorded audio intact; do not generate additional sound effects,
  dialogue, crowd voices or instruments unless explicitly requested. non_diegetic_music is N/A. Never
  fabricate timestamps for lyrics with no verified alignment.
- The performer sings: the mouth moves with the words of this segment, the lips are visible whenever the framing
  allows it, the body rides the beat instead of a walk-on. Never write that the person speaks the line.
{seam_camera_rule}
- Do not describe an edit or a jump. Keep the actual vocal words and body movement unchanged.
- Song language in the shot: {song_lang}.
- Lines sung in this segment, with their local time (write each exact line inside <d>[Language] lyrics</d> in the action; do not translate):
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
Write visual descriptions, camera directions, sound descriptions and section headings in English.
Exact spoken dialogue and sung lyrics retain their original language, never translate or transliterate.
Enclose every spoken or sung line in <d>[Language] exact original words</d>, using an English language
name (or Original language if unknown). Visible written text may also retain its original language
in explicitly labelled quotations, for example: The sign reads "original text".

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
9. Exactly one [Shot 1] line. Timestamps are local to the generated clip. For a continuation,
   add the actual carried overlap duration to new-action times. Song lyric times supplied below are
   ALREADY local, including overlap: copy them without another shift.
10. The last line of every segment except the final one states what the subject is still doing when it ends.
11. A continuing segment opens with a continuation block covering the first ~3 seconds: ZERO new scenery nouns.
    Show the same ongoing physical action, position, light and camera view with one small visible movement
    (a step, breath or weight shift), then develop the next action. Do not copy this rule or recite negatives
    about objects entering, light changing or the camera being locked.
12. Style, subjects, location and light are written identically in every segment; only the action changes.
13. Speech: short lines of 7-9 words, about one every 2.5 s, formatted
    At 00:04.700: [speaking, Russian] <d>[Russian] \u041a\u0443\u0434\u0430 \u0434\u0430\u043b\u044c\u0448\u0435?</d>. For any other language use its English name and the original spoken words. Without speech, never mention speech.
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


def continuity_context(prompt):
    """Retain appearance and final action, not the preceding dialogue."""
    def visual(text):
        return re.sub(r"<d\b[^>]*>.*?</d\s*>","",text,flags=re.I|re.S).strip()
    identity=_section_body(prompt,"subject_definitions:")
    action=_section_body(prompt,"detailed_description:")
    summary=_section_body(prompt,"summary:")
    rows=["Identity: "+visual(identity)[:3000]] if identity else []
    if summary:rows.append("Established scene: "+visual(summary)[:1200])
    if action:rows.append("Final action and camera: "+visual(action)[-1600:])
    return "\n".join(rows) if rows else visual(str(prompt))[-1600:]


def writer_messages(idea, plan, style="", refs=(), language="ru", extra="", only=None, previous_prompt="",
                    song=None, sound=""):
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
            lines.append(f"    кадр: {b.get('shot', 'medium')} — {song_framing(plan,b['index'])}")
            for ln in vocal_lines(b):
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
    head+="\n"+REFERENCE_STORY_RULES
    if refs:head+="\nResolved reference roles:\n"+"\n".join(f"{k}: {v}" for k,v in connected_reference_roles(refs).items())
    if song:
        indices=range(len(beats)) if only is None else [only]
        for idx in indices:
            camera=seam_camera_lines(plan,idx)
            if camera:
                head+="\nMandatory camera timing for requested segment "+str(idx+1)+":\n"+"\n".join(camera)+"\nUse these exact timing lines in detailed_description. They override any conflicting framing.\n"
        if only is not None:
            head+=f"\nCarried context: {beats[only].get('overlap',0)/core.FPS:.3f} s; generated duration: {beats[only]['frames']/core.FPS:.3f} s.\n"
            head+="\nPlanned camera framing: "+song_framing(plan,only)+".\n"
        mine = vocal_lines(beats[only]) if only is not None else [ln for b in beats for ln in vocal_lines(b)]
        sung = "\n".join(f"  {ln['t']:.2f} s - {ln['text']}" for ln in mine)
        if not sung:
            sung="  (No verified lyric text for this interval. Follow the recorded audio naturally; do not invent words or assume an instrumental passage.)"
        if only is not None and beats[only].get("vocal_continuation"):
            sung+=("\n  A word continues across the opening; preserve the rear view and vocal motion without repeating the word." if plan.get("protect_seam_face") is not False else "\n  A word continues across the opening; preserve the established camera and vocal motion without repeating the word.")
        head += "\n" + (SONG_RULES.replace("{seam_camera_rule}", "- Follow the planned framing except for mandatory face-hidden intervals below. Those intervals override close-ups.\n- For protected continuation joins, move smoothly into the shared rear angle before the join and preserve it across the overlap." if plan.get("protect_seam_face") is not False else "- Face protection at joins is disabled. The face and lips may remain visible across a join; preserve camera, identity, natural motion and lip-sync. Do not hide the face solely because of a join.")
                         .replace("{song_lang}", str(song.get("lang") or "the language of the track"))
                         .replace("{song_lines}", sung))
    if only is not None:
        head += f"\n\nWrite SEGMENT {only + 1} of {len(beats)} ONLY."
        head += "\nAim for 350-650 English words plus exact lyric text. No alternative versions or repeated sections. Stop after non_diegetic_music."
        slices = _idea_beats(plan["idea"] or idea, len(beats))
        mine = slices[only]
        lines = [f"This is segment {only + 1} of {len(beats)}.", f"Your part of the idea (this one only): {mine}"]
        if language and language!="auto":
            lines.append(f"Requested spoken language: {language}. Keep literal speech in its original language.")
        if style: lines.append("Visual style: "+str(style))
        if sound: lines.append("Sound direction: "+str(sound))
        if extra: lines.append("Additional direction: "+str(extra))
        for ref in refs or (): lines.append("Reference: "+str(ref))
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
                lines.append(continuity_context(previous_prompt))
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


_DIALOGUE_LITERAL = re.compile(r"<d\b[^>]*>[^<]*</d\s*>", re.I)
_QUOTED_LITERAL = re.compile(r'(?i)(\b(?:says?|speaks?|whispers?|shouts?|sings?|chants?|reads?|displays?|inscription|lyrics|dialogue|subtitle|text on screen)\b[^\n"\u201c\u201d]{0,100})(?:"[^"\n]*"|\u201c[^\u201d\n]*\u201d|\u00ab[^\u00bb\n]*\u00bb)')
def _descriptive_text(text):
    text = _DIALOGUE_LITERAL.sub(" ", text)
    return _QUOTED_LITERAL.sub(lambda m:m.group(1)+" ",text)

def _foreign_script(text):
    import unicodedata
    return any(ch.isalpha() and "LATIN" not in unicodedata.name(ch,"") for ch in text)

def check_prompt_rules(prompt, continuation=False):
    """Список нарушений правил H3 (пусто — промт годится).

    Правила: язык, секции и их порядок, тип задачи, `[Shot 1]`, отсутствие слова cut; у продолжающего отрезка —
    блок продолжения в начале описания.
    """
    text = str(prompt or "")
    if not text.strip():
        return ["промт пустой"]
    bad = []
    descriptive = _descriptive_text(text)
    if _foreign_script(descriptive):
        bad.append("\u041e\u043f\u0438\u0441\u0430\u043d\u0438\u0435 \u0434\u043e\u043b\u0436\u043d\u043e \u0431\u044b\u0442\u044c \u043d\u0430 \u0430\u043d\u0433\u043b\u0438\u0439\u0441\u043a\u043e\u043c; \u0440\u0435\u0447\u044c \u0438 \u0432\u043e\u043a\u0430\u043b \u0432 <d> \u043d\u0430 \u0438\u0441\u0445\u043e\u0434\u043d\u043e\u043c \u044f\u0437\u044b\u043a\u0435")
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
    action=_section_body(text,"detailed_description:")
    shots=re.findall(r"(?m)^\s*\[Shot (\d+)\]",_descriptive_text(action))
    if shots!=["1"]:
        bad.append("описание кадра должно начинаться со строки [Shot 1]")
    if "non_diegetic_music:" in order and not _section_body(text, "non_diegetic_music:"):
        bad.append("пустая строка non_diegetic_music — для ролика без музыки напиши N/A")
    low = descriptive.lower()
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
    """Убрать блок размышлений и служебную обвязку вокруг промта (приём Native: модель кладёт ответ в think)."""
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


def normalize_writer_prompt(prompt):
    rows=[]
    names=[x.rstrip(":") for x in PROMPT_SECTIONS]
    pattern=re.compile(r"^\s*(?:#{1,6}\s*)?(?:\*\*)?("+ "|".join(names)+r")\s*:(?:\*\*)?\s*(.*)$",re.I)
    literal=False
    for line in str(prompt).strip().splitlines():
        if not literal:
            match=pattern.match(line)
            if match:
                rows.append(match.group(1).lower()+":")
                if match.group(2):rows.append(match.group(2))
            elif not re.fullmatch(r"\s*```(?:text|markdown|md)?\s*",line,re.I):rows.append(line)
        else:rows.append(line)
        if re.search(r"<d\b",line,re.I):literal=True
        if re.search(r"</d\s*>",line,re.I):literal=False
    return "\n".join(rows).strip()

def check_action_times(action,beat):
    """Distinguish explicit clip timecodes from clocks within the depicted world."""
    duration=float(beat["frames"])/core.FPS
    action=_descriptive_text(action)
    for m in re.finditer(r"(?<![\d:])(\d{1,2}):(\d{2}(?:\.\d{1,3})?)(?![\d:])",action):
        minutes,secs=m.groups()
        before=action[max(0,m.start()-65):m.start()]
        after=action[m.end():m.end()+45]
        clock=bool(re.search(r"\b(?:clock|watch|alarm|time of day|display)\b[^.!?;]{0,40}$",before,re.I)
                   or re.match(r"\s*(?:a\.?m\.?|p\.?m\.?|in the morning|in the evening)\b",after,re.I))
        timeline=bool("." in secs or minutes=="00" or re.search(r"\b(?:timestamp|timecode|clip time|shot time|elapsed|playback)\s*[:=]?\s*(?:at\s+)?$",before,re.I)
                      or re.match(r"\s*(?:into the (?:shot|clip)|of the (?:shot|clip))\b",after,re.I))
        if clock and not timeline:continue
        # A plain hour:minute value (e.g. 7:30) is ambiguous, not evidence
        # of a clip timestamp. Explicit clip timings remain strictly checked.
        if not timeline and 1<=int(minutes)<=23 and float(secs)<60:continue
        if float(secs)>=60 or int(minutes)*60+float(secs)>duration+.05:
            return [f"Timestamp {m.group(0)} is outside the {duration:.3f}s generated shot. Use local times."]
    return []

def check_local_times(prompt,beat):
    return check_action_times(_section_body(prompt,"detailed_description:"),beat)


def parse_answer(text, plan, expect=None, index=None, continuation=False, song=None):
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
        normalized=normalize_writer_prompt(prompt)
        if len(normalized)>12000:
            raise ValueError("Answer too long for one H3 prompt. Return one concise complete version.")
        prompts.append(normalized)
    out = []
    for i, (item, prompt) in enumerate(zip(segs, prompts)):
        idx = int(index) if index is not None else i
        if song:
            prompt=protect_song_prompt(prompt,plan,idx)
        cont = bool(plan["beats"][idx].get("overlap")) if 0 <= idx < len(plan["beats"]) else bool(continuation)
        broken = check_prompt_rules(prompt, continuation=cont)
        if 0<=idx<len(plan["beats"]):broken+=check_local_times(prompt,plan["beats"][idx])
        if broken:
            raise ValueError(f"Писатель нарушил правила промта H3 (отрезок {idx + 1}): " + "; ".join(broken[:4]))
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

_STRICT_NOTE = ("Return ONLY the JSON object specified above, with no commentary. "
                "Write descriptions in English; preserve original dialogue and lyrics in <d>[Language] words</d>. "
                "Return one prompt string per requested segment.")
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
        shot_line = (" " + song_framing(plan,i).capitalize() + ".") if song else ""
        sung = "\n".join(f"At {ln['t']:.3f}s: [singing] <d>[Original language] {ln['text']}</d>."
                         for ln in vocal_lines(b)) if song else ""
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
        if refs and any(explicit_reference_role(*spec) for spec in reference_specs(refs).values()):
            lines=lines[:lines.index("retention_analysis:")+1]+[f"{k}: {v}" for k,v in connected_reference_roles(refs).items()]
        lines += [
            "detailed_description:",
            f"{opening}{shot_line} {style_line or 'Photorealistic live-action, natural light and believable physical movement.'} {beat_text}" + (" " + closing if not sung else ""),
            *([sung,closing] if sung else []),
            "overall_soundscape:",
            ("The recorded track carries the sound: only the room adds breath, cloth and room tone on top of it." if song
             else sound_line or "The quiet ambience of the room and the small sounds the action itself makes."),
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
        prompt="\n".join(lines)
        if song: prompt=protect_song_prompt(prompt,plan,i)
        out.append({"index": i, "prompt": prompt, "note": draft})
    return {"title": " ".join(sentences)[:60], "logline": " ".join(sentences), "segments": out}


def missing_song_lines(prompt, beat):
    """Check the original words in the literal dialogue blocks, not translated summaries."""
    import unicodedata
    def normalized(text):
        return "".join(c for c in unicodedata.normalize("NFC",str(text)).casefold()
                       if c.isalnum() or unicodedata.category(c).startswith("M"))
    chunks=[]
    scope=_section_body(prompt,"detailed_description:") if "detailed_description:" in prompt else prompt
    for match in _DIALOGUE_LITERAL.finditer(scope):
        body=re.sub(r"^<d\b[^>]*>|</d\s*>$","",match.group(),flags=re.I).strip()
        body=re.sub(r"^\[[^\]]+\]\s*","",body)
        chunks.append(body)
    combined=normalized(" ".join(chunks))
    missing=[]
    offset=0
    for line in vocal_lines(beat):
        original=str(line.get("text") or "")
        phrase=normalized(original)
        if not phrase:continue
        pos=combined.find(phrase,offset)
        if pos<0:missing.append(original)
        else:offset=pos+len(phrase)
    return missing


# The production Series writer asks for creative fields, not H3 syntax.
WRITER_PROFILES={
    "auto":"Match the user's genre, tone and intended audience.",
    "music":"Choreograph visible movement and camera to the actual song. Develop a memorable recurring motif.",
    "film":"Build cause and effect, physically continuous action and believable character responses.",
    "advertising":"Keep the advertised product recognizable; show its use and visual benefits without inventing claims.",
    "dialogue":"Use natural short speech, reactions and consistent speaker identity.",
    "ambient":"Favor subtle environmental motion, atmosphere and a sustained visual composition.",
    "viral":"Use a clear visual hook, escalating comic or dramatic action, and a memorable payoff.",
}

WRITER_HINTS={
    "refs":"Use only exact reference labels from the connected slot list. Omission is handled by the application.",
    "json":"Return a single JSON object with quoted keys and string values. Do not wrap it in prose.",
    "fields":"Include all five creative fields: subject, summary, opening, action, ending.",
    "language":"Keep visual descriptions in English; preserve only actual spoken words in their original language.",
    "syntax":"Never include shot markers, H3 headings, edit terms or generation parameters in creative fields.",
    "lyrics":"Do not write or quote song lyrics. The application inserts the exact vocal text.",
}

def adaptive_writer_hints(metrics):
    """Fixed instructions only; never paste arbitrary model errors into a system prompt."""
    from collections import Counter
    counts=Counter()
    for m in metrics or []:
        if not isinstance(m,dict):continue
        for item in m.get("errors") or []:
            error=str(item.get("error") if isinstance(item,dict) else item).lower()
            if "unknown reference" in error:counts["refs"]+=1
            elif "missing creative field" in error:counts["fields"]+=1
            elif "json object" in error:counts["json"]+=1
            elif "in english" in error:counts["language"]+=1
            elif "lyrics" in error or "dialogue tags" in error:counts["lyrics"]+=1
            elif any(x in error for x in ("headings","editing terminology","shot markers","commentary")):counts["syntax"]+=1
    return [key for key,n in counts.most_common(2) if n>=2]

def delivered_shot_seconds(plan,index):
    """Actual clip-local delivery limit, including carried overlap but excluding export padding."""
    beats=plan["beats"]
    b=beats[index]
    cursor=sum(int(x["frames"])-int(x.get("overlap") or 0) for x in beats[:index])
    start=cursor-int(b.get("overlap") or 0)
    end=int(plan.get("film_frames") or 0)
    frames=int(b["frames"])
    return max(0,min(frames,end-start) if end else frames)/core.FPS


DIRECTOR_CONTINUITY_RULES = (
    "Treat each extend as one physically continuous take: retain location, camera axis, character positions, "
    "wardrobe state (including shoes), object ownership, hand occupancy and movement direction. "
    "Place incompatible location or viewpoint changes at existing cut boundaries; never teleport a subject "
    "between unrelated interiors on an extend. If no cut exists, plan a plausible continuous transition or "
    "keep the action in the current location. Do not solve an impossible transition by inventing motion. "
    "Use the bible to establish distinct stable identities and costumes for recurring supporting people, "
    "and keep their roles distinct. Every handoff describes a concrete final pose, movement or prop state. "
    "The next goal advances that state, never replays a completed action. Repeated musical motifs may recur "
    "but each recurrence must add a reaction, visual variation or escalation. Vary framing on cuts; do not "
    "reset camera geometry across extends. Finish required story events before the delivered duration ends; "
    "the generated tail may be trimmed. "
)



def normalize_visual_contract(value):
    """Validate director-owned invariant descriptions, independent of shot-local reference slots."""
    if value is None:
        return {}
    if not isinstance(value,dict) or not isinstance(value.get("subjects"),dict):
        raise ValueError("Director: visual_contract requires a subjects object")
    subjects=value["subjects"]
    if len(subjects)>16:
        raise ValueError("Director: visual_contract supports up to 16 recurring subjects")
    clean={}
    for key,text in subjects.items():
        key=str(key)
        if not re.fullmatch(r"[1-9]\d?",key) or not isinstance(text,str) or not text.strip() or len(text)>800:
            raise ValueError("Director: invalid canonical subject")
        text=" ".join(text.split())
        if text.casefold() in {"exact invariant english identity and appearance","appearance and identity in english","canonical description","..."} or _foreign_script(text) or re.search(r"<(?:Subject|Picture|Video|Audio|d)\b",text,re.I) or any(x in text for x in PROMPT_SECTIONS):
            raise ValueError("Director: canonical subjects must be English, without shot-local labels")
        clean[key]=text
    world=value.get("world","")
    if not isinstance(world,str) or len(world)>1800 or not world.strip():
        raise ValueError("Director: invalid or empty visual world")
    return {"subjects":clean,"world":" ".join(world.split())}


def expand_contract_subjects(data,contract):
    """Expand selected stable IDs; never silently replace an explicit conflicting description."""
    registry=(contract or {}).get("subjects",{})
    if isinstance(data,dict) and isinstance(data.get("subject"),list):
        ids=data["subject"]
        if not ids or len(ids)>16 or len(set(map(str,ids)))!=len(ids) or any(type(i) not in (int,str) or str(i) not in registry for i in ids):
            raise SceneFieldError("Return only known canonical Subject IDs in the subject list.",["subject"])
        data={**data,"subject":"\n".join(f"<Subject {i}>" for i in map(str,ids))}
    if not registry or not isinstance(data,dict) or not isinstance(data.get("subject"),str):
        return data
    lines=[]
    for line in data["subject"].splitlines():
        marker=re.fullmatch(r"\s*<Subject ([1-9]\d?)>\s*[:\-]?\s*",line)
        if marker:
            key=marker.group(1)
            if key not in registry:
                raise SceneFieldError("Unknown canonical Subject ID "+key+"; describe a new subject explicitly.",["subject"])
            lines.append("<Subject "+key+">: "+registry[key])
        else:
            lines.append(line)
    return {**data,"subject":"\n".join(lines)}


def contract_subject_issues(subject,contract):
    """Exact invariant wording catches drift; semantic contradictions in action need review."""
    registry=(contract or {}).get("subjects",{})
    if not registry:
        return []
    found={}
    for line in str(subject or "").splitlines():
        m=re.match(r"^\s*<Subject (\d+)>\s*[:\-]?\s*(.*)$",line)
        if m:
            found[m[1]]=" ".join(m[2].split())
    issues=[f"Subject {key} differs from director's canonical description; copy it verbatim."
            for key,desc in registry.items() if key in found and found[key]!=desc]
    for key,desc in found.items():
        other=next((k for k,v in registry.items() if k!=key and v==desc),None)
        if other is not None:
            issues.append(f"Subject {key} uses the canonical description of Subject {other}; retain the stable ID.")
    return issues


_STATE_FIELDS=("location","wardrobe","cast","props","hands","pose","camera","movement","lighting")


def continuity_state_issues(data,previous,continuing,strict=False):
    """Opening state is a literal snapshot of the preceding END, not a second action."""
    if not strict:return []
    issues=[]
    end=data.get("state")
    required=("location","wardrobe","cast","props","hands","pose","camera","movement")
    def valid(state):
        return isinstance(state,dict) and all(isinstance(state.get(k),str) and state[k].strip() and len(state[k])<=400 for k in required)
    if not valid(end):
        issues.append(("Final state must contain short concrete location, wardrobe, cast, props, hands, pose, camera and movement.",["state"]))
    if continuing and isinstance(previous,dict) and any(previous.get(k) for k in _STATE_FIELDS):
        opening=data.get("opening_state")
        if not valid(opening):
            issues.append(("Extend requires opening_state with the same concrete state fields.",["opening_state","opening","state"]))
        else:
            mismatch=[k for k in _STATE_FIELDS if isinstance(previous.get(k),str) and previous[k].strip()
                      and " ".join(str(opening.get(k) or "").split())!=" ".join(re.sub(r"<d\b[^>]*>.*?</d\s*>","",re.sub(r"<(?:Picture|Video|Audio) \d+>","reference from the preceding shot",previous[k]),flags=re.I|re.S).split())]
            if mismatch:
                issues.append(("Extend opening_state must copy preceding final state verbatim: "+", ".join(mismatch),
                               ["opening_state","opening","action","ending","state"]))
    return issues


def exact_song_cue_issues(prompt,beat):
    """Compare every planned lyric occurrence and local timestamp, not a substring search."""
    scope=_section_body(prompt,"detailed_description:")
    planned=[(round(float(x["t"]),3),str(x["text"]).strip()) for x in vocal_lines(beat)]
    actual=[]
    for m in re.finditer(r"(?m)^\s*At ([\d.]+)s:\s*\[singing\]\s*<d>\[[^\]\n]+\]\s*(.*?)</d>\s*\.?\s*$",scope):
        actual.append((round(float(m[1]),3),m[2].strip()))
    total=len(_DIALOGUE_LITERAL.findall(prompt))
    if actual!=planned or total!=len(planned):
        return ["Recorded vocal cues differ from the plan (words, order, local timestamps, duplicate or extra dialogue). Restore exact planned cues; do not rewrite the recording."]
    return []


def director_messages(plan,style="",extra="",profile="auto",song=None,prior=(),indices=None,bible="",accepted=(),refs=(),visual_contract=None):
    rows=[]
    for b in plan["beats"]:
        text=" / ".join(str(x["text"]) for x in vocal_lines(b))
        rows.append({"index":b["index"],"seconds":round(b["frames"]/core.FPS,2),
                     "link":b.get("link"),"delivered_seconds":round(delivered_shot_seconds(plan,b["index"]),3),"lyrics":text[:450],
                     "music_section":b.get("music_section","unknown"),"rhythm":music_beat_context(plan,b["index"]) if song else {},
                     "protected":bool(seam_camera_windows(plan,b["index"])) if song else False})
    selected=list(range(len(rows))) if indices is None else list(indices)
    example={"bible":"Recurring character, outfit, visual world and story arc.",
             "beats":[{"index":i,"goal":"Visible event.","handoff":"Final physical state.","staging":{}} for i in selected],
             "visual_contract":{"subjects":{},"world":""}}
    system=("Plan a coherent film before writing individual shots. Return ONLY one valid JSON object. "
            "Use exactly these keys and types: "+json.dumps(example)+". "
            "Replace the example sentences with distinct scene events. Return exactly one complete row for EACH requested index, in order: "
            +json.dumps(selected)+". Each goal and handoff is one short English sentence (at most 18 words each). "
            "Keep the bible under 100 words. If an established bible is supplied, return it unchanged. Do not change timing, links, lyrics or references. "
            "Return a visual_contract object: subjects is a map from stable numeric Subject IDs (strings) to exact English invariant identity and appearance descriptions; world is a concise description of fixed geography, palette, lighting and prop layout per recurring location. Inspect actual attached images, distinguish face identity from appearance. Record garment length, material, color, trim, footwear, hair and accessories only when visible or explicitly specified. If pixels are unavailable, preserve the reference without inventing those details. For deliberate user-requested wardrobe changes, put only invariant identity in the canonical description and describe the authorized changes in the beats at motivated transitions. Do not put Picture numbers, pose, momentary action or filenames in canonical descriptions. Keep the whole contract compact. Each recurring individual has one stable Subject ID; stable ensemble counts and fixed props are part of the world. If the film has no recurring characters, return an empty subjects map and a concrete nonempty world; never invent people. Return the established visual_contract unchanged if provided. "
            "Develop distinct events and maintain physical continuity on extend links. "
            "Existing accepted scenes are fixed. Preserve the established bible if provided. "
            "The roadmap is context only, not additional requested rows. Reserve the final resolution for the last segment unless the user explicitly asks otherwise. Never replace user-specified appearance or locations with invented alternatives. Reference descriptions are authoritative; do not infer appearance from filenames. No markdown or commentary.")
    system+=(" Each beat may include compact staging in English. Use place (stable short name, repeat on cuts), "
             "layout (fixed furniture, doors or steering wheel at first visit), positions (stable subject ID to physical position and role, "
             "not screen side), outfits (ID to visible outfit only on first appearance or authorized change). "
             "Use short plain phrases. Physical seats and driver do not change with camera angle. "
             "On cuts use shot wide/medium/close/ots/detail/two and move static/track/pan/push/handheld. "
             "Preserve the dialogue axis. Omit unchanged details on extends. Do not invent details. "
             "For changing costumes keep invariant identity separate from wardrobe.")
    system+=" "+REFERENCE_STORY_RULES+" "+DIRECTOR_CONTINUITY_RULES
    if song and plan.get("protect_seam_face") is False:
        system+=" Face protection at joins is disabled. Do not plan a face-hiding camera angle solely because of a join; visible faces and lips are allowed."
    info={"idea":plan["idea"],"style":style,"extra":extra,"profile":WRITER_PROFILES.get(profile,WRITER_PROFILES["auto"]),
          "song":bool(song),"segments":[rows[i] for i in selected],"requested_indices":selected,
          "roadmap":[{"index":x["index"],"link":x["link"],"music_section":x["music_section"]} for x in rows],
          "existing":[x for x in prior or [] if isinstance(x,dict) and x.get("index") in selected],
          "established_bible":bible,"approved_plan":list(accepted or []),"reference_notes":list(refs or []),"resolved_reference_roles":connected_reference_roles(refs),"established_visual_contract":visual_contract or {}}
    return [{"role":"system","content":system},{"role":"user","content":json.dumps(info,ensure_ascii=False)}]

def validate_director(data,plan):
    if not isinstance(data,dict) or not isinstance(data.get("bible"),str) or not data["bible"].strip():
        raise ValueError("Director: missing story bible")
    beats=data.get("beats")
    if not isinstance(beats,list) or len(beats)!=len(plan["beats"]):raise ValueError("Director: wrong number of beats")
    clean=[]
    for i,row in enumerate(beats):
        if not isinstance(row,dict) or row.get("index")!=i:raise ValueError("Director: wrong beat index")
        goal=row.get("goal");handoff=row.get("handoff")
        if not all(isinstance(x,str) and x.strip() and len(x)<=1200 for x in (goal,handoff)):
            raise ValueError(f"Director: empty or oversized beat {i+1}")
        clean.append({"index":i,"goal":goal.strip(),"handoff":handoff.strip(),**staging.clean_cues(row.get("staging"))})
    result={"bible":data["bible"].strip()[:4000],"beats":clean}
    if data.get("visual_contract") is not None:
        result["visual_contract"]=normalize_visual_contract(data["visual_contract"])
    return result

def director_chunk(data,indices):
    """Recover only complete rows with unambiguous requested indices."""
    if not isinstance(data,dict):raise ValueError("Director: expected JSON object")
    rows=data.get("beats")
    if not isinstance(rows,list):raise ValueError("Director: missing beats")
    found={}
    for row in rows:
        if not isinstance(row,dict):continue
        i=row.get("index")
        if isinstance(i,str) and re.fullmatch(r"0|[1-9]\d*",i):i=int(i)
        if type(i) is not int:continue
        if i not in indices:continue
        goal=row.get("goal");handoff=row.get("handoff")
        if all(isinstance(x,str) and x.strip() and len(x)<=1200 for x in (goal,handoff)):
            if i in found:raise ValueError(f"Director: duplicate beat {i}")
            found[i]={"index":i,"goal":goal.strip(),"handoff":handoff.strip(),**staging.clean_cues(row.get("staging"))}
    return found

def director_token_budget(messages, model=""):
    """Output budget only; no assumption about a provider's actual context window."""
    if str(model).strip().lower()=="hermes":
        return 6144
    try:
        info=json.loads(messages[1]["content"])
        if "required_subject_ids" in info:return 3072
        n=len(info.get("requested_indices",[]))
    except (ValueError,TypeError,KeyError,IndexError):
        n=1
    return min(4096,max(1152,896+160*n))


def director_partial_json(text):
    """Recover fully closed rows only from a top-level JSON prefix.
    Never repair or invent unfinished fields, or extract examples from reasoning.
    """
    raw=str(text or "").lstrip()
    if raw.startswith("```"):
        raw=re.sub(r"^```(?:json)?\s*","",raw,count=1)
    if not raw.startswith("{"):return {}
    decoder=json.JSONDecoder()
    pos=1;out={}
    def ws(i):
        while i<len(raw) and raw[i].isspace():i+=1
        return i
    try:
        while True:
            pos=ws(pos)
            if pos>=len(raw) or raw[pos]=="}":break
            key,pos=decoder.raw_decode(raw,pos)
            pos=ws(pos)
            if not isinstance(key,str) or raw[pos]!=":":break
            pos=ws(pos+1)
            if key=="beats":
                if raw[pos]!="[":break
                pos+=1;rows=[]
                out["beats"]=rows
                while True:
                    pos=ws(pos)
                    if raw[pos]=="]":pos+=1;break
                    value,pos=decoder.raw_decode(raw,pos)
                    if not isinstance(value,dict):return out
                    rows.append(value)
                    pos=ws(pos)
                    if raw[pos]=="]":pos+=1;break
                    if raw[pos]!=",":return out
                    pos+=1
            else:
                value,pos=decoder.raw_decode(raw,pos)
                if key=="bible" and isinstance(value,str):out["bible"]=value
                elif key=="visual_contract" and isinstance(value,dict):out["visual_contract"]=value
            pos=ws(pos)
            if raw[pos]=="}":break
            if raw[pos]!=",":break
            pos+=1
    except (ValueError,IndexError):
        pass
    return out


def write_director(plan,fetch,style="",extra="",profile="auto",song=None,prior=(),refs=(),resume=None,progress=None,require_visual_contract=False,locked_beats=()):
    if fetch is None:raise ValueError("Director requires an LLM")
    n=len(plan["beats"]);accepted={};bible="";attempts=0;visual_contract={}
    typed_subjects={str(n) for role,n in reference_specs(refs).values() if role in ("face","appearance")}
    if not n:raise ValueError("Director: empty timeline")
    if isinstance(resume,dict):
        accepted.update(director_chunk({"beats":resume.get("beats",[])},list(range(n))))
        if isinstance(resume.get("bible"),str):bible=resume["bible"].strip()[:4000]
        if resume.get("visual_contract"):visual_contract=normalize_visual_contract(resume["visual_contract"])
    # Explicit user-locked rows override recovered director output, and are never requested again.
    locked=director_chunk({"beats":list(locked_beats or [])},list(range(n)))
    if len(locked)!=len(locked_beats or []):raise ValueError("Director: invalid or duplicate locked beats")
    accepted.update(locked)
    def planning_context():
        keys=set(sorted(accepted)[-5:]) | set(locked)
        return [accepted[i] for i in sorted(keys)]
    def report(phase,indices=(),reason=""):
        if progress:
            progress({"phase":phase,"accepted":len(accepted),"total":n,"attempt":attempts,
                      "indices":list(indices),"reason":reason,
                      "checkpoint":{"bible":bible,"beats":[accepted[i] for i in sorted(accepted)],**({"visual_contract":visual_contract} if visual_contract else {})}})
    def accept(data,indices):
        nonlocal bible,visual_contract
        if not isinstance(data,dict):raise ValueError("Director: expected JSON object")
        found=director_chunk({"beats":data.get("beats",[])},indices)
        if not bible and isinstance(data.get("bible"),str):bible=data["bible"].strip()[:4000]
        if not visual_contract and data.get("visual_contract"):
            try:visual_contract=normalize_visual_contract(data["visual_contract"])
            except ValueError:pass  # preserve complete beat rows; recover contract separately
        accepted.update(found)
        return len(found)
    def ask(indices,reason=""):
        nonlocal attempts
        messages=director_messages(plan,style,extra,profile,song,prior,indices,bible,
                                   planning_context(),refs=refs,visual_contract=visual_contract)
        if reason:messages.append({"role":"user","content":"Return only the requested missing indices. Use complete JSON with no commentary. Keep staging compact or omit it if needed. Never skip goal or handoff."})
        attempts+=1
        report("request",indices,reason)
        text=""
        try:
            text=strip_thinking(fetch(messages))
            data=_json_block(text)
            # Single-shot repair sometimes returns the requested row without its envelope.
            if (len(indices)==1 and isinstance(data,dict) and "beats" not in data
                    and {"index","goal","handoff"}<=data.keys()):
                data={**data,"beats":[data]}
            if not isinstance(data,dict) or not isinstance(data.get("beats"),list):
                data=director_partial_json(text)
            count=accept(data,indices)
        except (ValueError,RuntimeError,OSError) as exc:
            # collect_chat attaches only actual answer content on a failed stream.
            # Cancellation and transport failures without usable rows must surface.
            partial=getattr(exc,"partial_answer","")
            count=accept(director_partial_json(partial),indices) if partial else 0
            reason=type(exc).__name__+": "+str(exc)[:160]
            report("retry",indices,reason)
            if "cancelled" in str(exc).lower():raise
            if not count and not isinstance(exc,ValueError):raise
            return count,reason
        reason="" if count==len(indices) else "Incomplete JSON or missing entries"
        report("accepted" if not reason else "retry",indices,reason)
        return count,reason
    report("start")
    # Prefer one request for ordinary clips. Conservative size guard on serialized
    # context; larger timelines or dense lyrics use smaller requests.
    missing=[i for i in range(n) if i not in accepted]
    while missing:
        indices=missing[:24]
        while len(indices)>1:
            messages=director_messages(plan,style,extra,profile,song,prior,indices,bible,
                                       planning_context(),refs=refs,visual_contract=visual_contract)
            if sum(len(m["content"]) for m in messages)<=32000:break
            indices=indices[:max(1,len(indices)//2)]
        count,error=ask(indices)
        remaining=[i for i in indices if i not in accepted]
        # Retry only missing rows, in small groups; switch to single-row repair
        # immediately if the model makes no progress.
        while remaining:
            group=remaining[:5]
            count,error=ask(group,error)
            group=[i for i in group if i not in accepted]
            if group:
                for index in group:
                    for _ in range(2):
                        count,error=ask([index],error)
                        if index in accepted:break
                    if index not in accepted:
                        raise ValueError(f"Director: incomplete entry {index}; last error: {error}")
            remaining=[i for i in remaining if i not in accepted]
        missing=[i for i in missing if i not in accepted]
    ordered=[accepted[i] for i in range(n)]
    if not bible:
        request=[{"role":"system","content":'Return one JSON object {"bible":"Recurring character, outfit, visual world and story arc."}. Write a nonempty description in at most 100 English words. Do not rewrite the events.'},
                 {"role":"user","content":json.dumps({"idea":plan["idea"],"style":style,"extra":extra,"accepted_plan":ordered,"reference_notes":list(refs or [])},ensure_ascii=False)}]
        for _ in range(2):
            attempts+=1;report("bible",(),"Missing story bible")
            try:
                data=_json_block(strip_thinking(fetch(request)))
                v=data.get("bible") if isinstance(data,dict) else None
                if isinstance(v,str) and v.strip():
                    bible=v.strip()[:4000];break
            except ValueError:pass
    # Typed face/appearance slots must have an explicit stable contract; old untyped
    # plans remain compatible. Recover only the missing contract, not the roadmap.
    if (require_visual_contract and not visual_contract) or not typed_subjects <= set(visual_contract.get("subjects",{})):
        request=[{"role":"system","content":
            'Return ONLY {"visual_contract":{"subjects":{},"world":""}} with actual values. Use stable numeric subject IDs as keys and exact English descriptions as values. For a characterless film use an empty subjects map and a concrete world; never invent a person. '
            "Include every requested stable Subject ID. Inspect the attached pictures; face and appearance have distinct roles. Preserve exact visible garment, length, material, colors, trim, footwear, hair and accessories. "
            "If images are unavailable, preserve reference appearance generically; do not guess. No Picture/Subject labels in descriptions. Preserve explicit user-requested outfit changes in the already planned events; do not rewrite the events."},
            {"role":"user","content":json.dumps({"idea":plan["idea"],"style":style,"extra":extra,"bible":bible,"accepted_plan":ordered,"required_subject_ids":sorted(typed_subjects),"reference_notes":list(refs or []),"established_visual_contract":visual_contract},ensure_ascii=False)}]
        for _ in range(2):
            attempts+=1;report("bible",(),"Missing visual contract")
            try:
                value=_json_block(strip_thinking(fetch(request)))
                candidate=normalize_visual_contract(value.get("visual_contract") if isinstance(value,dict) else None)
                if candidate and typed_subjects<=set(candidate.get("subjects",{})):
                    visual_contract=candidate;break
            except ValueError:pass
        if not visual_contract or not typed_subjects<=set(visual_contract.get("subjects",{})):
            raise ValueError("Director: incomplete visual contract; preserve the roadmap and retry only the contract")
    report("complete")
    return {"director":validate_director({"bible":bible,"beats":ordered,**({"visual_contract":visual_contract} if visual_contract else {})},plan),"attempts":attempts}


def scene_end_state(data):
    # Planned state, not an observation of rendered frames.
    out={"identity":str(data.get("subject") or "")[:1200],"end_action":str(data.get("ending") or "")[:1200]}
    optional=data.get("state")
    if isinstance(optional,dict):
        for key in ("location","pose","hands","props","movement","camera","lighting","emotion","wardrobe","cast"):
            if isinstance(optional.get(key),str) and optional[key].strip():
                out[key]=optional[key].strip()[:400]
    return out

def scene_history_context(history,index):
    """Only approved earlier scenes; old asset numbers are not current slots."""
    rows=[]
    for row in history or []:
        if not isinstance(row,dict) or type(row.get("index")) is not int or not 0<=row["index"]<index:
            continue
        clean={"index":row["index"]}
        for key in ("identity","event","action","end_action","location","pose","hands","props","movement","wardrobe","cast"):
            value=row.get(key)
            if isinstance(value,str) and value.strip():
                value=re.sub(r"<(?:Picture|Video|Audio) \d+>","reference from an earlier scene",value)
                clean[key]=re.sub(r"<d\b[^>]*>.*?</d\s*>","",value,flags=re.I|re.S)[:1200]
        rows.append(clean)
    return sorted(rows,key=lambda x:x["index"])[-5:]

def visual_action_key(text):
    text=_descriptive_text(str(text or "")).casefold()
    return " ".join(re.findall(r"[a-z0-9]+",text))

def continuation_prompt_warnings(previous,current,continuing,song=None):
    """Advisory duplicate dialogue/music restart check, never edits literal speech."""
    if not continuing or not previous or song:
        return []
    def spoken(text):
        rows=[]
        for line in re.findall(r"<d\b[^>]*>(.*?)</d\s*>",text,re.I|re.S):
            line=re.sub(r"^\s*\[[^\]]+\]\s*","",line)
            words=re.findall(r"[^\W_]+",line.casefold(),re.UNICODE)
            if len(words)>=4:rows.append(" ".join(words))
        return set(rows)
    warnings=[]
    if spoken(previous)&spoken(current):
        warnings.append("Repeated complete dialogue on Extend; verify that the speaker intentionally repeats it, rather than replaying the previous event.")
    music=_section_body(current,"non_diegetic_music:")
    old_music=_section_body(previous,"non_diegetic_music:")
    if old_music and old_music.strip().lower() not in ("n/a","none") and re.search(r"\b(?:music|score|soundtrack|track|melody|theme)\s+(?:starts|begins|restarts|opens)\b|\b(?:restart|repeat)\s+(?:the\s+)?(?:intro|opening music)\b",music,re.I):
        warnings.append("Possible soundtrack restart on Extend; keep the ongoing music unless the story explicitly calls for a new cue.")
    return warnings


def story_quality_warnings(data,history,index,plan):
    """Lexical indicators, not semantic or visual verification."""
    warnings=[]
    action=visual_action_key(data.get("action"))
    for row in scene_history_context(history,index):
        old=visual_action_key(row.get("action"))
        if len(action.split())>=5 and action==old:
            warnings.append(f"Identical action to segment {row['index']+1}; verify intentional repetition.")
            break
        # A high lexical overlap is only a review hint: repeated chorus
        # choreography and deliberate motifs are legitimate.
        from difflib import SequenceMatcher
        if min(len(action.split()),len(old.split()))>=10 and SequenceMatcher(None,action,old,autojunk=False).ratio()>=.90:
            warnings.append(f"Very similar action to segment {row['index']+1}; verify intentional repetition.")
            break
    if index<len(plan["beats"])-1 and re.search(r"\b(?:the end|final credits|end credits|fade to black)\b",str(data.get("ending","")),re.I):
        warnings.append("Possible premature ending; review narrative progression.")
    if index and plan["beats"][index].get("link")=="extend":
        previous=next((r for r in reversed(list(history or [])) if isinstance(r,dict) and r.get("index")==index-1),{})
        state=data.get("state") if isinstance(data.get("state"),dict) else {}
        prev_location=previous.get("location")
        location=state.get("location")
        if isinstance(prev_location,str) and isinstance(location,str) and visual_action_key(prev_location)!=visual_action_key(location):
            warnings.append("Location description changed on Extend; verify a physically visible transition or use Cut.")
    return warnings


class SceneFieldError(ValueError):
    def __init__(self,message,fields):
        super().__init__(message)
        self.fields=tuple(fields)

REFERENCE_STORY_RULES = (
    "Reference roles are authoritative, not creative suggestions. Asset titles and filenames are metadata only; "
    "never turn a character sheet, collage, lookbook, face photo, file title or reference label into a physical prop, "
    "glowing card, sign, screen or extra person. A prop must be motivated by the story or explicitly designated as a prop. "
    "When overview and face references describe the same subject, use the overview for styling, silhouette and wardrobe, "
    "the face reference for precise facial identity in every angle and expression. Do not copy one person's face onto "
    "their mother, friends, crowd or other subjects. Define each distinct main person separately. "
    "Only an explicitly supplied previous-final-frame continuity slot is a continuity image. An Extend link alone does "
    "not turn another image into a previous frame. The actual preceding video state governs continuity. "
    "Reserve any hidden sampled padding beyond the delivered shot for expendable ongoing motion, never new dialogue, lyrics or required story beats. "
    "Track location, wardrobe, footwear, held items, which hand holds each item, ownership, pose and camera. "
    "Items must be picked up, transferred, pocketed or set down visibly before changing owner or disappearing. "
    "Maintain plausible geography, entrances, exits and travel; avoid teleports, impossible object trajectories, "
    "unmotivated wardrobe transformations and duplicate actions. A protected rear view hides the face and mouth "
    "including reflections; never request a frontal view or visible lip-sync during that protected interval. "
    "After the interval reveal the face only if framing permits. Song section labels such as [Verse 1], [Chorus 2] "
    "and [Instrumental] are metadata, never sung or spoken words."
)

def reference_specs(refs):
    specs={}
    for ref in refs or ():
        m=re.match(r"^\s*<(Picture|Video|Audio) (\d+)>\s*(.*)$",str(ref))
        if not m:continue
        kind,num,note=m.groups()
        note=note.strip().lstrip("-").strip()
        label=f"<{kind} {num}>"
        role="continuity" if kind=="Picture" and note.casefold()=="previous segment's final frame, continuity only" else ""
        subject=1
        if kind=="Picture":
            typed=re.fullmatch(r"role=(appearance|face|location|prop|style|unspecified)(?:; subject=([1-9]\d?))?",note)
            if typed:
                role=typed.group(1);subject=int(typed.group(2) or 1)
        specs[label]=(role,subject)
    return specs

def explicit_reference_role(role,subject):
    who=f"<Subject {subject}>"
    return {
        "appearance": f"Overall appearance of {who}: preserve exact visible body proportions, silhouette, hairstyle, makeup, garment material, length, color, trim, footwear and accessories. Preserve the reference outfit unless an explicit user-requested wardrobe change is shown with a motivated transition. Visual reference material only, never a physical object or collage. A designated face reference for this subject takes precedence for facial identity.",
        "face": f"Exact facial identity of {who}: preserve facial proportions, eyes, nose, lips and jawline through every expression and angle. This face reference has priority over the overall look for this subject. Do not apply this face to any other person.",
        "location": "Use the reference for the intended location, architecture, spatial layout and environment; not a new character or a physical photo.",
        "prop": "Use the reference for the designated physical prop only; retain its design, ownership and handling as required by the scene.",
        "style": "Use the reference for the requested visual style, lighting and palette, not as an object, location or character to introduce.",
        "continuity": "Preserve the established visual state and camera continuity at the opening.",
    }.get(role)

def role_conflict(value,specs):
    """Check explicit false slot assignments; not a general semantic detector."""
    for label,(role,subject) in specs.items():
        # Catch explicit assignments before a slot (the old matcher only read after it).
        has_face=any(r=="face" and n==subject for r,n in specs.values())
        has_look=any(r=="appearance" and n==subject for r,n in specs.values())
        if role=="appearance" and has_face and re.search(r"\b(?:exact|precise)\s+(?:facial identity|face)\s+(?:shown\s+)?(?:in|from|of)\s*"+re.escape(label),value,re.I):
            return label+" is the appearance reference, not the designated facial identity. Use the connected face slot."
        if role=="face" and has_look and re.search(r"\b(?:dress|boots|costume|wardrobe|outfit|clothing|hairstyle)\b[^.\n<>]{0,180}\b(?:shown|depicted|visible)\s+in\s*"+re.escape(label),value,re.I):
            return label+" is the designated face reference, not the costume/appearance reference."
        bare=label.strip("<>")
        pattern=r"(?<!\w)(?:"+re.escape(label)+"|"+re.escape(bare)+r")(?!\d)\s*(?::|[-=]|is\b|serves as\b|provides\b|supplies\b|shows\b|anchors\b|matches\b|used (?:as|for)\b|\s+)\s*([^\n.;]{1,230})"
        for m in re.finditer(pattern,value,re.I):
            clause=m.group(1)
            if re.search(r"\b(?:not|never|no|neither)\b",clause,re.I):continue
            if role!="continuity" and re.search(r"\b(?:previous (?:final frame|frame|segment|shot)|continuity[- ]only|continuity reference|continuity of|continuity from|anchors continuity)\b",clause,re.I):
                return label+" is not a previous-frame continuity image. Use only its connected role."
            if role in ("appearance","face","style") and re.search(r"\b(?:glowing|neon|physical|handheld)\s+(?:card|sign|photo|picture|screen)\b|\b(?:prop|object)\s+(?:she|he|held|carried|in her hand)\b",clause,re.I):
                return label+" is visual reference material, not a physical prop. Rewrite the affected action without inventing a prop."
    return None

SCENE_WRITER_SCHEMA = """You are a film director. Return ONE short JSON object, no markdown:
{"subject":"appearance and identity in English",
 "summary":"one sentence describing the visible event",
 "opening":"initial physical action and camera",
 "action":"2-3 concrete connected visible actions",
 "ending":"final physical action and camera",
 "sound":"diegetic ambient sound",
 "music":"music description or N/A",
 "retention":"roles of supplied reference labels in English"}
All listed fields are strings. Include "state" (object of short English strings: location, pose, hands, props, movement, camera, lighting, emotion, wardrobe, cast) describing the FINAL visible state. When a director visual contract is supplied, state is required. On an Extend also include "opening_state" with the same state keys: literally copy the preceding final state values before developing any new action. Do not write section headings, shot markers, technical parameters,
editing terminology, or explanations. Describe a single continuous shot. Use English for
visual and sound descriptions. For spoken dialogue, if requested, use exact original words
inside <d>[Language] words</d>. Do not invent dialogue unrelated to the idea.
Only use supplied reference labels; describe their role when known. The application binds omitted connected slots. Photos of one person share
one subject. Assign every distinct recurring person a separate <Subject N> on its own line.
Treat attached reference pixels as authoritative: inspect the actual face, hair, pattern, garment,
shoes and accessories. Never override visible reference details to illustrate a lyric or invent
unseen details from a filename. If images are unavailable, preserve the reference appearance without
guessing specifics. Only describe a second person's look independently; never transfer the first face.
Keep a continuous location's wall patterns, doors, lights, furniture, camera axis and weather fixed.
Carry object ownership, hand occupancy, body pose, direction and physical momentum into the next
segment. No teleportation, floating limbs or impossible gestures. Enter and leave the frame visibly.
For 5-10 seconds use 1-2 main actions plus reaction, not a list of simultaneous complex stunts.
A wardrobe change needs explicit user direction and a motivated transition.
Keep wardrobe, identity and physical continuity. Distinguish worn clothes from props held in hands;
do not put on a garment already worn. Describe who holds each important prop, and keep it through
the handoff until visibly transferred, pocketed or set down. Never assign two recurring people one
Subject number, even when both work at the same place. Keep their identifiers and roles stable across
the series; background crowds remain background. Use the exact angle-bracket reference labels, never
bare Picture/Video/Audio numbers. Each repeated chorus should advance the visible event with a new
reaction, framing on a new shot, or a growing group; do not mechanically repeat a completed turn,
gesture or entrance. Preserve the final physical state and explicitly describe location, wardrobe,
hands and props in the optional state object when relevant. Keep the total answer concise.
Do not write clip timestamps for visual actions: the application owns the timeline. A time on a clock or watch in the scene is allowed; explicitly identify it as a clock reading or time of day. Do not copy asset filenames or Russian reference titles into English retention descriptions.
"""

def scene_writer_messages(plan,index,style="",refs=(),language="auto",extra="",sound="",previous_prompt="",song=None,director=None,state=None,profile="auto",hints=(),scene_history=()):
    b=plan["beats"][index]
    parts=_idea_beats(plan["idea"],len(plan["beats"]))
    continuing=b.get("link")=="extend"
    duration=b["frames"]/core.FPS
    system=SCENE_WRITER_SCHEMA+"\n"+REFERENCE_STORY_RULES+"\nCreative profile: "+WRITER_PROFILES.get(profile,WRITER_PROFILES["auto"])
    for hint in list(dict.fromkeys(h for h in hints if isinstance(h,str) and h in WRITER_HINTS))[:2]:
        system+="\n"+WRITER_HINTS[hint]
    lines=[f"Full story for context: {plan['idea']}",
           f"Shot duration: {duration:.3f} seconds. Develop the action, do not replay earlier events.",
           f"Delivered clip-local limit: {delivered_shot_seconds(plan,index):.3f}s. Complete every essential event and final pose before that limit, not in hidden generation padding.",
           f"Spoken language: {language or 'auto'}"]
    if director:
        d=validate_director(director,plan)
        lines.extend(["Series bible: "+d["bible"],"Director's assigned event: "+d["beats"][index]["goal"],
                      "Required end state: "+d["beats"][index]["handoff"]])
        if index+1<len(parts):lines.append("Next planned event: "+d["beats"][index+1]["goal"])
        cue=staging.resolve(d,plan,index)
        if cue:
            lines.append("Director staging (applied by compiler for visible IDs only). Respect these anchors and camera; describe action without restating them: "+json.dumps(cue))
        contract=d.get("visual_contract")
        if contract:
            lines.append("IMMUTABLE DIRECTOR VISUAL CONTRACT (stable Subject IDs): "+json.dumps(contract,ensure_ascii=False))
            if contract.get("subjects"):
                system=system.replace("All listed fields are strings.", "Use a JSON array of registered IDs for subject, or a marker-based string for mixed or new subjects. Other listed fields are strings.")
                system=system.replace('"subject":"appearance and identity in English"', '"subject":'+json.dumps([next(iter(contract["subjects"]))]))
                lines.append("When only registered subjects appear, return subject as a JSON list of the visible stable IDs. Do not include absent people. For mixed or new subjects use the text format below.")
            lines.append("In the mixed text format, for each registered subject PRESENT in this shot, output ONLY its stable ID marker in the subject field, e.g. <Subject 1> on its own line. Multiple present registered subjects use separate marker-only lines. The application expands each marker into its exact canonical description; DO NOT rewrite, paraphrase or append appearance text to a registered marker. A genuinely new subject not in the registry needs its own unused ID and English description. Put physical action in opening/action/ending. Use the fixed world layout. Only explicitly planned wardrobe changes may vary; never reinterpret an appearance reference to match a lyric. Return state with concrete location, wardrobe, cast, props, hands, pose, camera and movement (use explicit none when absent).")
    else:
        lines.append("Current story beat: "+parts[index])
        if index+1<len(parts):lines.append("Next story beat for handoff only: "+parts[index+1])

    earlier=scene_history_context(scene_history,index)
    if earlier:
        lines.append("Approved earlier story events and recurring identity (context only; never replay them unless explicitly intended): "+json.dumps(earlier,ensure_ascii=False))
        lines.append("Retain recurring identity across new scenes, but do not inherit old camera position or pose across a new scene. A wardrobe change needs explicit story motivation.")
    lines.append("Complete only the assigned event. Do not perform the next event or conclude the story early. Respect the user's setting, weather and props.")
    if style:lines.append("Visual style: "+style)
    if extra:lines.append("Additional direction: "+extra)
    if sound:lines.append("Sound direction: "+sound)
    if refs:
        lines.append("Connected references and roles (authoritative; do not reinterpret):\n"+"\n".join(map(str,refs)))
        lines.append("Resolved slot roles:\n"+"\n".join(f"{label}: {role}" for label,role in connected_reference_roles(refs).items()))
    if continuing:
        lines.append("Continue the established action, camera, lighting and identity. Opening shows the ongoing physical action before advancing. Never jump to an unrelated location or reset the viewpoint on extend; if a director goal conflicts with this link, keep a plausible visible transition or defer the location change to a cut. Do not replay a completed gesture, change shoes already worn, or silently move props between hands.")
        overlap=int(b.get("overlap") or 0)
        if overlap:
            lines.append(f"The first {overlap/core.FPS:.3f}s are carried motion context, not a fresh scene. Maintain the predecessor's direction, velocity, hand positions and camera trajectory. Continue with natural small motion; do not restart, freeze, repeat or instantly recompose the shot. Introduce new story actions only after carried context. Preserve existing timed lyrics and protected camera intervals exactly.")
        lines.append("End in a physically plausible moving handoff, not an abrupt freeze. Do not assign new dialogue, lyrics or required story beats to any hidden generation padding beyond the delivered shot duration.")
        if previous_prompt:
            lines.append(continuity_context(previous_prompt))
            lines.append("The preceding spoken lines and music intro are already delivered. Do not replay them on Extend. Continue any existing soundtrack rather than restarting its intro unless explicitly planned. Use only new clip-local dialogue and times; intentional repeated dialogue or musical cues are allowed only when required by the story.")
        if isinstance(state,dict):
            # Slot numbers may shift when a previous-frame reference is inserted.
            # Earlier dialogue is context, not new speech for the next segment.
            safe_state={}
            for k,v in state.items():
                if k not in ("identity","end_action","location","pose","hands","props","movement","camera","lighting","emotion","wardrobe","cast") or not isinstance(v,str):
                    continue
                v=re.sub(r"<(?:Picture|Video|Audio) \d+>","reference from the preceding shot",v)
                v=re.sub(r"<d\b[^>]*>.*?</d\s*>","",v,flags=re.I|re.S)
                safe_state[k]=v[:1200]
            lines.append("Previous planned final state: "+json.dumps(safe_state,ensure_ascii=False))
            if director and director.get("visual_contract"):
                lines.append("Copy every supplied previous final-state field literally into opening_state on this Extend. New actions and visible entrances occur AFTER the inherited motion context. Do not silently reset cast, position, wardrobe, camera, props or hand occupancy.")
    else:lines.append("Establish a new shot; preserve recurring identity, wardrobe and prop ownership unless the story explicitly changes them. A new shot may change camera angle or location without inheriting the predecessor's geometry.")
    if song:
        if plan.get("protect_seam_face") is False:
            system+="\nFace protection at joins is disabled. The face and lips may remain visible across a join. Do not hide the face solely because of a join; preserve natural camera and vocal continuity."
        system+="\nA recorded song is locked. Do not write any spoken or sung words, dialogue tags or new music. The application inserts only verified lyrics and their timestamps. Keep only the actual singer lip-syncing, not other characters unless explicitly requested. Do not obscure the mouth with food or hands during lyrics; finish the phrase before biting, kissing or covering the lips. Follow the audio naturally where words are unverified. Choreograph movement to the music. "
        lines.append("Planned framing: "+song_framing(plan,index))
        music=music_beat_context(plan,index)
        if music["direction"]:lines.append("Song section direction: "+music["direction"])
        if music["bpm"]:lines.append("Estimated track tempo: "+str(music["bpm"])+" BPM. Use for movement pacing only.")
        if music["beat_times_new_action"]:lines.append("Detected beat positions in new action: "+str(music["beat_times_new_action"]))
        if music["relative_energy_db"] is not None:lines.append("Measured mean audio level relative to track peak RMS: "+str(music["relative_energy_db"])+" dB. Use for relative movement intensity, not inferred mood.")
        lines.append("Vocal evidence: "+json.dumps(music["vocal_evidence"],ensure_ascii=False)+". Missing detections do not establish silence.")
        lines.extend(seam_camera_lines(plan,index))
        if b.get("lyrics"):
            lines.append("Lyrics for visual meaning ONLY (never quote in your answer): "+" / ".join(str(x["text"]) for x in vocal_lines(b)))
        else:lines.append("No verified lyrics in this interval. Do not assume silence.")
    return [{"role":"system","content":system},{"role":"user","content":"\n".join(lines)}]


def connected_reference_roles(refs):
    """Use only connected slots; names may be filenames or non-English text.
    Never infer a person's identity or a specific pose from an asset name.
    """
    roles={}
    specs=reference_specs(refs)
    for ref in refs:
        m=re.match(r"^\s*<(Picture|Video|Audio) (\d+)>\s*(.*)$",str(ref))
        if not m:continue
        kind,num,note=m.groups()
        label=f"<{kind} {num}>"
        if kind=="Picture":
            role=("Preserve the established visual state and camera continuity at the opening."
                  if specs.get(label,("",1))[0]=="continuity"
                  else "Preserve the relevant visible appearance, design and identity shown in this reference wherever it applies to the described scene.")
        elif kind=="Video":
            role="Use the relevant visual and motion information from this connected video according to the intended action."
        else:
            role="Preserve the relevant audio characteristics supplied by this reference according to its intended role."
        spec=specs.get(label,("",1))
        roles[label]=explicit_reference_role(*spec) or role
    return roles


_BARE_SLOT = re.compile(r"(?<![<\w])(?:Picture|Video|Audio) [1-9]\d*(?![>\w])")
# Match only a semicolon introducing an explicit separate singular human role.
_CO_SUBJECT = re.compile(r";\s*(?:the|an?|another)\s+(?:(?:same|other|young|older|middle-aged|male|female)\s+)*(?:security guard|cashier|taxi driver|driver|waiter|waitress|bartender|shopkeeper|teacher|doctor|nurse|police officer|man|woman|boy|girl)\b",re.I)


def normalize_scene_slots(value,labels):
    def repair(text):
        return _BARE_SLOT.sub(lambda m: "<"+m.group()+">" if "<"+m.group()+">" in labels else m.group(),text)
    # Quoted spoken words and dialogue literals are not reference metadata.
    return "".join(part if i%2 else repair(part) for i,part in enumerate(re.split(r"(<d\b[^>]*>.*?</d\s*>)",value,flags=re.I|re.S)))


def compile_scene_fields(data,plan,index,refs=(),song=None,visual_contract=None,staging_cues=None):
    if not isinstance(data,dict):raise ValueError("Return one JSON object with creative scene fields.")
    roles=connected_reference_roles(refs)
    labels=set(roles)
    b=plan["beats"][index]
    specs=reference_specs(refs)
    # Normalize known bare slot labels without concealing unknown slot numbers.
    data=expand_contract_subjects(dict(data),visual_contract)
    for key in ("subject","summary","opening","action","ending","sound","music","retention"):
        value=data.get(key)
        if isinstance(value,str):
            value=normalize_scene_slots(value,labels)
            if _BARE_SLOT.search(_descriptive_text(value)):
                raise SceneFieldError("Use exact connected reference labels in "+key,[key])
            data[key]=value
    # Check references before any deterministic cleanup; never conceal a fabricated slot.
    original_refs={key:set(re.findall(r"<(?:Picture|Video|Audio) \d+>",str(data.get(key) or "")))-labels
                   for key in ("subject","summary","opening","action","ending","sound","music","retention")}
    bad=[key for key,unknown in original_refs.items() if unknown]
    if bad:
        raise SceneFieldError("Unknown reference labels: "+", ".join(sorted(set().union(*(original_refs[k] for k in bad)))),bad)
    for key in ("subject","summary","opening","action","ending","sound","music","retention"):
        conflict=role_conflict(str(data.get(key) or ""),specs)
        if conflict:
            affected=["subject","summary","opening","action","ending","retention","state"] if key=="retention" else [key,"state"]
            raise SceneFieldError(conflict,affected)
    def field(name,required=False):
        value=data.get(name)
        if not isinstance(value,str):value=""
        value=value.strip()
        if name=="retention" and _foreign_script(_descriptive_text(value)):
            # An optional retention row with foreign metadata is replaced by the
            # authoritative connected-slot role. Keep valid English rows.
            value="\n".join(line for line in value.splitlines() if not _foreign_script(_descriptive_text(line)))
        if song:
            # The fixed audio is authoritative. Remove complete generated
            # dialogue literals; exact planned lyrics are inserted below.
            value=re.sub(r"<d\b[^>]*>.*?</d\s*>","",value,flags=re.I|re.S).strip()
        if required and not re.search(r"[A-Za-z]",value):raise SceneFieldError("Missing creative field: "+name,[name])
        if len(value)>5000:raise SceneFieldError("Creative field too long: "+name,[name])
        if re.search(r"(?im)^\s*(?:subject_definitions|summary|retention_analysis|detailed_description|overall_soundscape|non_diegetic_music)\s*:",value):
            raise SceneFieldError("Return creative text only, without H3 headings: "+name,[name])
        if song and re.search(r"</?d\b",value,re.I):
            raise SceneFieldError("Song lyrics are inserted by the application. Do not include dialogue tags.",[name])
        descriptive=_descriptive_text(value)
        if re.search(r"(?im)^\s*\[Shot \d+\]",descriptive):
            raise SceneFieldError("Shot markers are added by the application: "+name,[name])
        if any(phrase in descriptive.lower() for phrase in META_PHRASES):
            raise SceneFieldError("Remove technical or writer commentary from "+name,[name])
        if _foreign_script(descriptive):raise SceneFieldError("Write descriptive text in English: "+name,[name])
        if re.search(r"\b(?:cut|cuts|cutting)\b",descriptive,re.I):
            raise SceneFieldError("Describe visible action without editing terminology: "+name,[name])
        if name in ("opening","action","ending"):
            issues=check_action_times(value,b)
            if issues:raise SceneFieldError(issues[0],[name])
        return value
    subject=field("subject",True); summary=field("summary",True)
    opening=field("opening",True); action=field("action",True); ending=field("ending",True)
    sound=field("sound") or "Natural ambience and sounds of the visible action."
    if song and not song.get("allow_ambient"):
        sound="The existing recorded track carries the sound. Natural lip synchronization with its original vocal; no additional voices, dialogue, sound effects or music."
    music="N/A" if song else field("music") or "N/A"
    retention=field("retention")
    roles=connected_reference_roles(refs)
    labels=set(roles)
    all_fields="\n".join((subject,summary,opening,action,ending,sound,music,retention))
    actual=set(re.findall(r"<(?:Picture|Video|Audio) \d+>",all_fields))
    if actual-labels:
        bad=[key for key in ("subject","summary","opening","action","ending","sound","music","retention")
             if set(re.findall(r"<(?:Picture|Video|Audio) \d+>",str(data.get(key) or "")))-labels]
        raise SceneFieldError("Unknown reference labels: "+", ".join(sorted(actual-labels)),bad)
    # The slot map is authoritative. Missing mentions are syntax, not missing
    # creative action. Bind them here without copying filenames or inventing roles.
    authoritative={label for label,spec in specs.items() if explicit_reference_role(*spec)}
    if authoritative:
        retention="\n".join(line for line in retention.splitlines() if not any(label in line for label in authoritative))
    retained=set(re.findall(r"<(?:Picture|Video|Audio) \d+>",retention))
    missing=[label for label in roles if label not in retained]
    if missing:
        retention="\n".join(filter(None,[retention]+[f"{label}: {roles[label]}" for label in missing]))
    b=plan["beats"][index]
    # Split explicitly named co-subjects, without guessing gender or names from arbitrary prose.
    subject=re.sub(r";\s*(?=[A-Z][A-Za-z'-]{1,30}\s*:)", "\n", subject)
    subject_lines=subject.splitlines()
    used={int(m) for m in re.findall(r"<Subject (\d+)>",subject)}
    if not re.match(r"<Subject \d+>",subject_lines[0]):
        subject_lines[0]="<Subject 1> "+subject_lines[0];used.add(1)
    for j in range(1,len(subject_lines)):
        if re.match(r"^[A-Z][A-Za-z'-]{1,30}\s*:",subject_lines[j].strip()):
            n=next(n for n in range(1,100) if n not in used);used.add(n)
            subject_lines[j]=f"<Subject {n}> "+subject_lines[j].strip()
    subject="\n".join(subject_lines)
    contract_errors=contract_subject_issues(subject,visual_contract)
    if contract_errors:raise SceneFieldError("; ".join(contract_errors)+" For registered subjects return marker-only lines (e.g. <Subject 1>); the application inserts canonical text.",["subject","state","opening_state"])
    ids=re.findall(r"<Subject (\d+)>",subject)
    if _CO_SUBJECT.search(subject):
        raise SceneFieldError("Separate recurring people into individual <Subject N> lines; never merge roles.",["subject"])
    if any(len(re.findall(r"<Subject (\d+)>",line))>1 for line in subject.splitlines()):
        raise SceneFieldError("Put each distinct subject on its own line.",["subject"])
    if len(ids)!=len(set(ids)):
        raise SceneFieldError("Distinct people need separate, unique Subject numbers.",["subject"])
    if re.search(r";\s*[A-Z][A-Za-z'-]{1,30},\s*(?:an?\s+|a\s+)",subject):
        raise SceneFieldError("Describe each named person on a separate <Subject N> line.",["subject"])
    if b.get("overlap"):
        opening="The action is already in progress. "+opening
    rows=["subject_definitions:",subject,"summary:","[reference generation] "+summary]
    if labels:rows.extend(["retention_analysis:",retention])
    direction=staging.directions(staging_cues,subject,opening)
    if direction:
        opening=direction+" "+opening
    rows.extend(["detailed_description:","[Shot 1] "+opening,action])
    if song:
        lang=str(song.get("lang") or "Original language")
        if lang.lower()=="auto":lang="Original language"
        if not re.fullmatch(r"[A-Za-z][A-Za-z -]{0,40}",lang):lang="Original language"
        for line in vocal_lines(b):
            rows.append(f"At {float(line['t']):.3f}s: [singing] <d>[{lang}] {line['text']}</d>.")
    rows.extend([ending,"overall_soundscape:",sound,"non_diegetic_music:",music])
    prompt="\n".join(rows)
    if song:prompt=protect_song_prompt(prompt,plan,index)
    violations=check_prompt_rules(prompt,continuation=bool(b.get("overlap")))+check_local_times(prompt,b)
    if song:violations+=exact_song_cue_issues(prompt,b)
    if violations:raise ValueError("; ".join(violations[:4]))
    return prompt


def write_structured_segment(plan,fetch,index,style="",refs=(),language="auto",extra="",sound="",previous_prompt="",song=None,director=None,state=None,profile="auto",hints=(),scene_history=()):
    import time
    from .h3s_llm import WriterResponseTooLong
    messages=scene_writer_messages(plan,index,style,refs,language,extra,sound,previous_prompt,song,director,state,profile,hints,scene_history)
    error=""; data=None; repair=(); history=[]; started=time.monotonic()
    for attempt in range(1,4):
        if attempt==1:request=messages
        elif repair and isinstance(data,dict):
            request=messages+[{"role":"assistant","content":json.dumps(data,ensure_ascii=False)},
                {"role":"user","content":"Return only a JSON object containing corrected fields: "+", ".join(repair)+". Fix: "+error[:800]}]
        else:request=messages+[{"role":"user","content":"Return a corrected short JSON object with the same schema. Fix: "+error[:800]}]
        try:
            answer=fetch(request)
            patch=_json_block(strip_thinking(answer))
            if repair and isinstance(data,dict):
                if not isinstance(patch,dict):
                    raise SceneFieldError("Return a JSON object containing the requested corrected fields.",repair)
                changes={k:patch[k] for k in repair if k in patch}
                if any(k in changes for k in ("subject","opening","action","ending")) and "state" not in changes:
                    data.pop("state",None)
                data={**data,**changes}
            else:data=patch
            repair=()
            contract=(director or {}).get("visual_contract") or {}
            # Keep canonical identity in the returned scene state as well as in the final prompt.
            data=expand_contract_subjects(data,contract)
            cue=staging.resolve(director,plan,index)
            prompt=compile_scene_fields(data,plan,index,refs,song,visual_contract=contract,staging_cues=cue)
            state_errors=continuity_state_issues(data,state,plan["beats"][index].get("link")=="extend",strict=bool(contract))
            if state_errors:raise SceneFieldError(state_errors[0][0],state_errors[0][1])
            if previous_prompt and _section_body(previous_prompt,"detailed_description:")==_section_body(prompt,"detailed_description:"):
                raise SceneFieldError("Advance the physical action instead of repeating it.",["opening","action","ending","state"])
            warnings=story_quality_warnings(data,scene_history,index,plan)
            warnings.extend(continuation_prompt_warnings(previous_prompt,prompt,plan["beats"][index].get("link")=="extend",song))
            if _foreign_script(_descriptive_text(str(data.get("retention") or ""))):
                warnings.append("Foreign-language retention rows replaced with connected reference roles.")
            if song and any(re.search(r"<d\b[^>]*>.*?</d\s*>",str(data.get(key) or ""),re.I|re.S) for key in ("subject","summary","opening","action","ending","sound","retention")):
                warnings.append("Extra generated dialogue tags removed; original song lyrics inserted.")
            if len(str(data.get("action","")).split())<12:warnings.append("Brief action description; review visual detail.")
            metrics={"attempts":attempt,"seconds":round(time.monotonic()-started,2),"errors":history,
                     "warnings":warnings}
            return {"used":"llm","writer":"structured","attempts":attempt,"only":index,
                    "written":{"title":"","logline":"","segments":[{"index":index,"prompt":prompt,"note":"",
                     "scene_state":scene_end_state(data),**({"scene_opening":data["opening_state"]} if isinstance(data.get("opening_state"),dict) else {}),"story_event":{**scene_end_state(data),"event":str(data.get("summary") or "")[:1200],"action":str(data.get("action") or "")[:1200]},"writer_metrics":metrics}]}}
        except (ValueError,WriterResponseTooLong) as exc:
            error=str(exc)
            repair=getattr(exc,"fields",())
            history.append({"error":error[:800],"fields":list(repair)})
    raise ValueError(f"Scene writer, segment {index+1}: {error}")


def write_series(plan, fetch=None, style="", refs=(), language="ru", extra="", sound="", allow_fallback=True,
                 only=None, previous_prompt="", song=None, structured=False, director=None, state=None, profile="auto", hints=(), scene_history=()):
    """Промты для серии: писателем (если он есть) или шаблоном; при сбое писателя — шаблон и причина.

    `fetch(messages) -> текст ответа` — любая функция вызова модели, поэтому логика проверяется без LLM.
    `only` — писать промт одного отрезка: длинная серия не зависит от одного длинного ответа.
    """
    from .h3s_llm import WriterResponseTooLong
    messages = writer_messages(plan["idea"], plan, style=style, refs=refs, language=language, extra=extra,
                               only=only, previous_prompt=previous_prompt, song=song, sound=sound)

    def template(index=None):
        full = fallback_prompts(plan, style=style, sound=sound, refs=refs, song=song)
        if index is None:
            return full
        one = next((s for s in full["segments"] if s["index"] == int(index)), None)
        return {"title": full["title"], "logline": full["logline"], "segments": [one] if one else []}

    if fetch is None:
        return {"written": template(only), "used": "template", "messages": messages}
    if structured and only is not None:
        try:
            return write_structured_segment(plan,fetch,int(only),style,refs,language,extra,sound,previous_prompt,song,director,state,profile,hints,scene_history)
        except Exception as exc:
            if not allow_fallback:raise
            return {"written":template(only),"used":"template","error":str(exc),"only":only}

    expect = 1 if only is not None else None
    strict = messages + [{"role": "user", "content":
                          _STRICT_TEXT_NOTE if only is not None else _STRICT_NOTE}]
    answer, error, attempts, last_exc = "", "", 0, None
    try:
        for attempt in (0, 1):
            attempts = attempt + 1
            try:
                answer = fetch(messages if attempt == 0 else strict[:-1] + [{**strict[-1], "content": strict[-1]["content"] + "\nValidation failed: " + error[:800] + ". Correct only these violations; write the requested segment."}])
            except WriterResponseTooLong as exc:
                error,last_exc=str(exc),exc
                continue
            try:
                seg_plan = plan["beats"][int(only)] if only is not None else None
                cont = bool(seg_plan and seg_plan.get("overlap")) if seg_plan else False
                written = parse_answer(answer, plan, expect=expect, index=only, continuation=cont, song=song)
                for segment in written["segments"]:
                    conflict=role_conflict(segment["prompt"],reference_specs(refs))
                    if conflict:raise ValueError(conflict)
                if song:
                    for segment in written["segments"]:
                        missing=missing_song_lines(segment["prompt"],plan["beats"][segment["index"]])
                        if missing:
                            raise ValueError("Preserve these exact original sung lines inside <d> blocks, in order: "
                                             + " | ".join(missing)[:600])
                if only is not None and previous_prompt:
                    old_action = _section_body(previous_prompt, "detailed_description:")
                    new_action = _section_body(written["segments"][0]["prompt"], "detailed_description:")
                    if old_action and new_action and " ".join(old_action.split()).casefold() == " ".join(new_action.split()).casefold():
                        raise ValueError("The detailed action repeats the previous segment verbatim. Advance the action.")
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
                  cards=None, card_snaps=None, song=None, model_presets=None):
    """Серия → обычный проект пака: отрезки со связью, перекрытием и промтами.

    `existing` — уже сохранённый проект этой же серии: если раскладка отрезков та же, а новый промт
    пришёл из шаблона, оставляем написанный ранее (моделью) промт — перепланирование не должно молча
    затирать чужой текст рыбой.
    """
    from . import h3s_library as lib
    prompt_items = {s["index"]: s for s in (written or {}).get("segments", []) if isinstance(s, dict) and "index" in s}
    old = {i: seg for i, seg in enumerate((existing or {}).get("segments") or [])}
    same_layout = bool(old) and len(old) == len(plan["beats"]) and all(
        int(old[i].get("frames") or 0) == int(plan["beats"][i]["frames"])
        and old[i].get("link") == plan["beats"][i].get("link")
        and list(old[i].get("refs") or []) == list(refs or [])
        and not (cards or old[i].get("cards")) for i in old)
    prompts = {}
    for i, item in prompt_items.items():
        kept = old.get(i) if same_layout else None
        # рыба из шаблона не имеет права затирать уже написанный текст при перепланировании
        if kept and _is_draft(item) and str(kept.get("prompt") or "").strip():
            prompts[i] = kept["prompt"]
        else:
            prompts[i] = item["prompt"]
        if song and prompts[i]:
            prompts[i]=protect_song_prompt(prompts[i],plan,i)
    # Референсы серии: одни и те же ассеты на всех отрезках, чтобы метки <Picture N>/<Video N>
    # из промтов разрешались в каждом отрезке, а не только в первом.
    ref_ids = list(dict.fromkeys(str(r) for r in (refs or []) if str(r).strip()))
    asset_ids = {str(a.get("id")) for a in (assets or []) if a.get("file")}
    ref_ids = [r for r in ref_ids if r in asset_ids or r == core.AUDIO_INPUT_ID]
    # Персонажи-карточки: на отрезки идут ссылки (id/вес/вкл), а в проект — снимки из библиотеки.
    card_refs = core.normalize_card_refs([{"id": c} if isinstance(c, str) else c for c in (cards or [])])
    snaps = core.normalize_card_snaps(card_snaps or {})
    card_refs = [c for c in card_refs if c["id"] in snaps]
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
    keep_assets = [{k: a.get(k) for k in ("id", "name", "file", "subfolder", "type", "category", "memory") if k in a}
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
    card_refs = [c for c in card_refs if c["id"] in snaps]
    project = {"id": lib.clean_id(name or plan["idea"][:24] or "series"),
               "name": name or (written or {}).get("title") or plan["idea"][:60] or "Серия",
               "settings": dict(settings or {}), "model_presets": dict(model_presets or {}), "segments": segments, "assets": keep_assets,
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
    if isinstance((existing or {}).get("story_bible"),dict):
        b=existing["story_bible"]
        project["story_bible"]={"text":b.get("text",""),"states":b.get("states",{}) if same_layout else {}}
    project = core.normalize_project(project)
    project["settings"]["width"] = int(plan["width"])
    project["settings"]["height"] = int(plan["height"])
    project["settings"]["res_mode"] = "custom"
    if not plan["overlap_blocks"]:
        project["settings"]["continuation_method"]="h3studio"
    elif project["settings"].get("continuation_method") not in ("lf_protected","lf_guide","lf_av_tail","lf_audio_tail"):
        project["settings"]["continuation_method"]="overlap"
    project["settings"]["overlap_blocks"] = int(plan["overlap_blocks"])
    project["settings"]["continuity_ref"] = bool(plan["overlap_blocks"]) and bool(project["settings"].get("continuity_ref", True)) and not project["settings"].get("pi_scene_ref", False)
    project["settings"]["fps"] = core.FPS
    # Песня длиннее сетки H3: маркер конца режет фильм ровно по кадрам песни (30 с → 720 кадров),
    # последняя вокальная фраза остаётся внутри, а не обрывается на последнем блоке.
    film = int(plan.get("film_frames") or 0)
    total = sum(int(b["frames"]) for b in plan["beats"])
    if film and film < total:
        project["end"] = film
        project["end_mode"] = "fixed"
    for i, seg in enumerate(project["segments"]):
        limits = {"Picture":len(core.ordered_refs(project,seg)) + bool(core.continuity_picture(project,i)),
                  "Video":min(core.MAX_REF_VIDEOS,len(core.video_refs(project,seg))),
                  "Audio":min(core.MAX_REF_AUDIOS,len(core.audio_refs(project,seg)))}
        for card in core.card_labels(project,seg,i):
            for kind, key in (("Picture","image"),("Video","video"),("Audio","audio")):
                limits[kind] += len(card[key])
        for kind, number in re.findall(r"<(Picture|Video|Audio) (\d+)>",seg["prompt"]):
            if not 1 <= int(number) <= limits[kind]:
                raise ValueError(f"Segment {i+1}: <{kind} {number}> has no matching reference")
    # Carry the audit with the project only when it describes the actual prompt set.
    review=(written or {}).get("review")
    if isinstance(review,dict) and review.get("version") in (1,2):
        expected=[str((prompt_items.get(i) or {}).get("prompt") or "") for i in range(len(segments))]
        from .h3s_review import layout_fingerprint
        if expected==[s["prompt"] for s in project["segments"]] and review.get("layout_hash")==layout_fingerprint(plan,expected):
            project["stats"]["series"]["review"]=review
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
