"""CPU-only word-aligned pause selection for the Series music-video planner."""
import bisect
import os
import math
import re


def clean_words(rows, duration):
    """Normalize Whisper word timestamps; reject invalid/empty intervals."""
    out = []
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        try:
            start, end = float(row["start"]), float(row["end"])
        except (KeyError, TypeError, ValueError):
            continue
        if not math.isfinite(start) or not math.isfinite(end):
            continue
        if end <= start or end <= 0 or start >= duration:
            continue
        word = str(row.get("word") or row.get("text") or "").strip()
        if not word:
            continue
        out.append({"start": round(max(0, start), 3), "end": round(min(duration, end), 3),
                    "word": word})
    return sorted(out, key=lambda w: (w["start"], w["end"]))


def gap_at(words, at, min_pause=0.35):
    """Use the union of occupied word intervals, not merely the last start."""
    if not words:
        return {"safe": False, "gap": 0.0, "before": "", "after": "", "reason": "No word timestamps"}
    previous = max((w for w in words if w["start"] <= at),
                   key=lambda w: w["end"], default=None)
    upcoming = min((w for w in words if w["start"] > at),
                   key=lambda w: w["start"], default=None)
    gap = max(0.0, upcoming["start"] - previous["end"]) if previous and upcoming else 0.0
    safe = bool(previous and upcoming and previous["end"] + 0.02 <= at <= upcoming["start"] - 0.02
                and min_pause <= gap + 1e-9 <= 4.0)
    return {"safe": safe, "gap": round(gap, 3),
            "before": previous["word"] if previous else "",
            "after": upcoming["word"] if upcoming else "",
            "reason": "" if safe else ("Inside a word" if previous and previous["end"] >= at
                       else ("Long unverified gap; possible missed vocals" if gap>4.0 else "No verified pause of sufficient length"))}


def _manual_blocks(times, count, total_blocks, fps):
    if times is None:
        return None
    if not isinstance(times, list) or len(times) != count - 1:
        raise ValueError("Серия: количество ручных границ не соответствует числу сегментов")
    out = []
    for at in times:
        try:
            seconds = float(at)
        except (ValueError, TypeError):
            raise ValueError("Серия: время ручного стыка должно быть числом") from None
        if not math.isfinite(seconds):
            raise ValueError("Серия: некорректное время ручного стыка")
        block = round(seconds * fps / 17)
        if block <= 0 or block >= total_blocks:
            raise ValueError("Серия: ручной стык вне длительности песни")
        out.append(block)
    if out != sorted(set(out)):
        raise ValueError("Серия: ручные границы должны идти по порядку")
    return out


def choose_blocks(total_blocks, parts, limit, min_blocks, words, min_pause=0.35,
                  fps=24, manual=None, rhythm=None):
    """Partition 17-frame blocks; prefer edits inside verified vocal pauses.

    Dynamic programming over all legal H3 grid positions ensures that fixing one
    edit cannot accidentally create an undersized/over-budget neighbouring clip.
    """
    total_blocks, parts = int(total_blocks), int(parts)
    manual_at = _manual_blocks(manual, parts, total_blocks, fps)
    if parts == 1 and min_blocks <= total_blocks <= limit:
        return [total_blocks]
    ideal = total_blocks / parts
    if parts * min_blocks > total_blocks or parts * limit < total_blocks:
        raise ValueError("Серия: невозможно уложить отрезки в ограничения H3")
    beat_times = sorted(float(t) for t in (rhythm or {}).get('beats', []) if isinstance(t,(int,float)) and math.isfinite(t))
    seam_penalties = {}
    if words:
        # границы перебираются и на самом конце (pos == total_blocks), иначе KeyError на последней точке
        for pos in range(1, total_blocks + 1):
            gap = gap_at(words, pos * 17 / fps, min_pause)
            # Lexicographic priority: no rhythmic preference can outweigh a safe seam.
            at=pos*17/fps
            j=bisect.bisect_left(beat_times,at)
            near=min((abs(at-t) for t in beat_times[max(0,j-1):j+1]),default=1.0)
            bonus=max(0.0,1.0-near/.18) if gap["safe"] else 0.0
            seam_penalties[pos]=(0 if gap["safe"] else 1, -min(3.0,gap["gap"])*.15-bonus*.3 if gap["safe"] else 0.0)
    dp = {(0, 0): ((0,0.0), ())}
    for k in range(1, parts + 1):
        for pos in range(k * min_blocks, min(total_blocks, k * limit) + 1):
            best = None
            for size in range(min_blocks, limit + 1):
                prev = pos - size
                parent = dp.get((k - 1, prev))
                if parent is None:
                    continue
                if manual_at is not None and k < parts and pos != manual_at[k - 1]:
                    continue
                if k == parts and pos != total_blocks:
                    continue
                unsafe, secondary=parent[0]
                secondary += 2.5*((size-ideal)/max(ideal,1))**2
                if k<parts and words:
                    bad,penalty=seam_penalties[pos]
                    unsafe+=bad
                    secondary+=penalty
                cost=(unsafe,secondary)
                if best is None or cost < best[0]:
                    best = (cost, parent[1] + (size,))
            if best is not None:
                dp[k, pos] = best
    result = dp.get((parts, total_blocks))
    if result is None:
        raise ValueError("Серия: ручные стыки нарушают минимальную/максимальную длину H3; "
                         "переместите границы или измените количество сегментов")
    return list(result[1])


def local_time(start, beat, fps=24):
    """Song timestamps are on the final film; H3 extend includes prior context."""
    return round(float(start) - beat["start_frame"] / fps +
                 beat.get("overlap", 0) / fps, 3)


def _model_files(path):
    """CTranslate2 distributions use vocabulary.txt or vocabulary.json."""
    required = ("model.bin", "config.json", "tokenizer.json")
    try:
        names = required + tuple(n for n in ("vocabulary.json", "vocabulary.txt")
                                 if os.path.isfile(os.path.join(path, n)) and os.path.getsize(os.path.join(path, n)) > 0)
        if len(names) == len(required):
            return ()
        files = tuple((n, os.stat(os.path.join(path,n)).st_size,
                       os.stat(os.path.join(path,n)).st_mtime_ns) for n in names)
        return files if all(size > 0 for _,size,_ in files) else ()
    except OSError:
        return ()


def local_model_dir():
    """Choose the highest-priority complete local model, including nested roots."""
    from . import h3s_models_dl as models_dl
    roots = models_dl._folder_roots("whisper")
    preferences = ("large-v3-turbo", "large-v3", "medium", "small", "base", "tiny")
    candidates = {k: [] for k in preferences}
    for home in roots:
        if not os.path.isdir(home):
            continue
        for directory, dirs, _ in os.walk(home):
            name = os.path.basename(directory).lower()
            for key in preferences:
                if name == "faster-whisper-" + key:
                    candidates[key].append(directory)
    hub = os.path.join(os.path.expanduser("~"), ".cache", "huggingface", "hub")
    for key in preferences:
        for repo in ("models--Systran--faster-whisper-"+key,
                     "models--mobiuslabsgmbh--faster-whisper-"+key):
            snapshots = os.path.join(hub, repo, "snapshots")
            if os.path.isdir(snapshots):
                candidates[key].extend(os.path.join(snapshots,x) for x in sorted(os.listdir(snapshots)))
        for path in candidates[key]:
            if _model_files(path):
                return path
    return next((p for p in roots if _model_files(p)), None)


_WORD_RE = re.compile(r"[^\w\u0400-\u04FF]+", re.UNICODE)


def _norm_word(text):
    """Слово для сопоставления: регистр, пунктуация и «ё» не должны решать, та ли это строка."""
    return _WORD_RE.sub("", str(text or "").lower()).replace("ё", "е")


def align_lines(lines, words, min_confidence=0.5):
    """Временные границы строк из меток Whisper; текст пользователя остаётся как есть.

    Строка сопоставляется с распознанными словами по порядку, начиная от последнего найденного места:
    повторный припев поэтому попадает на следующее исполнение, а не на первое. Ненадёжное совпадение
    (меньше половины слов строки нашлось в окне) помечается `ambiguous`, чтобы UI предложил ручную правку,
    а не выдавал случайную границу за точную. Слова пользователя не заменяются ошибками распознавания:
    выходные `line` — ровно то, что ввёл человек.
    """
    rows, cursor = [], 0
    count = len(words or [])
    for line, section in lines or []:
        tokens = [t for t in (_norm_word(x) for x in str(line or "").split()) if t]
        if not tokens or not count:
            rows.append({"line": line, "section": section, "start": None, "end": None,
                         "confidence": 0.0, "ambiguous": True, "matched": 0})
            continue
        window = len(tokens) * 3 + 8
        best = None
        for start in range(cursor, min(count, cursor + window)):
            hits, first, last = 0, None, None
            i, j = 0, start
            limit = min(count, start + len(tokens) * 2 + 4)
            while i < len(tokens) and j < limit:
                if _norm_word(words[j].get("word")) == tokens[i]:
                    hits += 1
                    first = j if first is None else first
                    last = j
                    i += 1
                j += 1
            if hits and (best is None or (hits, -abs(start - cursor)) > (best[3], -abs(best[0] - cursor))):
                best = (start, first, last, hits)
        if not best or best[1] is None:
            rows.append({"line": line, "section": section, "start": None, "end": None,
                         "confidence": 0.0, "ambiguous": True, "matched": 0})
            continue
        _, first, last, hits = best
        confidence = round(hits / float(len(tokens)), 3)
        rows.append({"line": line, "section": section,
                     "start": round(float(words[first]["start"]), 3),
                     "end": round(float(words[last]["end"]), 3),
                     "confidence": confidence, "ambiguous": confidence < float(min_confidence),
                     "matched": hits, "word_indices": [j for j in range(first,last+1)] if hits==len(tokens) and last-first+1==hits else []})
        cursor = (int(last) if last is not None else cursor) + 1
    return rows


def lyrics_from_words(words):
    """Draft lyrics from Whisper word timing; punctuation and gaps start new lines."""
    words = clean_words(words, max((w["end"] for w in words), default=0.0) + 1)
    if not words:
        return ""
    rows, pending = [], []
    beginning, last_end = 0.0, 0.0
    for w in words:
        if pending and (w["start"] - last_end >= 0.55 or len(pending) >= 11
                        or pending[-1].endswith((".", "!", "?", "…"))):
            minutes, seconds = divmod(beginning, 60)
            rows.append(f"[{int(minutes)}:{seconds:05.2f}] " + " ".join(pending))
            pending = []
        if not pending:
            beginning = w["start"]
        pending.append(w["word"])
        last_end = w["end"]
    if pending:
        minutes, seconds = divmod(beginning, 60)
        rows.append(f"[{int(minutes)}:{seconds:05.2f}] " + " ".join(pending))
    return "\n".join(rows)

# ---------------------------------------------------------------- фоновая работа для UI
# Песня на 3 минуты на CPU считается десятками секунд: HTTP-ответ не должен столько висеть,
# иначе браузер/сервер обрывают соединение и кнопка «выглядит мёртвой».
_WORDS_JOBS: dict[str, dict] = {}
_LAST_RUN: dict[str, object] = {}          # чем закончился последний прогон: устройство, тип, длительность


def series_cpu_options(options=None):
    """ASR remains CPU-only; legacy options cannot activate a GPU backend."""
    options=options if isinstance(options,dict) else {}
    result={"mode":"fast","device":"cpu","batch":False,"force":bool(options.get("force"))}
    if options.get("asr_engine") in ("auto","whisper","gigaam","hybrid"):
        result["asr_engine"]=options["asr_engine"]
    return result


def start_words_job(song, language="auto", options=None):
    """Запустить распознавание и сразу вернуть id задания (слова забираются опросом)."""
    import threading
    import uuid

    if options is not None: options=series_cpu_options(options)
    # Bound retained finished jobs. Never evict an active analysis.
    done=sorted((k for k,v in _WORDS_JOBS.items() if v["status"]!="running"),
                key=lambda k:_WORDS_JOBS[k]["at"],reverse=True)
    for k in done[63:]:_WORDS_JOBS.pop(k,None)
    jid = uuid.uuid4().hex
    from . import h3s_vocal
    engine=h3s_vocal.resolve_engine(language,options or {})
    model=h3s_vocal.model_label(engine)
    _WORDS_JOBS[jid] = {"status": "running", "words": [], "lyrics": "", "error": "", "progress": 0.0,
                        "at": __import__("time").time(), "model": model, "asr_engine":engine, "backend":engine+" CPU",
                        "device": "cpu", "compute": ""}
    from . import h3s_gen

    def run():
        job = _WORDS_JOBS[jid]
        try:
            path = h3s_gen.asset_path({"file": song["file"], "subfolder": song.get("subfolder") or "",
                                       "type": song.get("type") or "input"})
            def step(p):
                job["progress"] = max(0.0, min(1.0, float(p)))
            if options:
                from . import h3s_vocal
                analysis = h3s_vocal.analyze(path,str(language or "auto"),options,step)
                words = clean_words(analysis["words"],float(song.get("seconds") or 36000))
                job.update({k:v for k,v in analysis.items() if k != "words"})
            else:
                words = clean_words(transcribe_words(path, language=str(language or "auto"), on_progress=step, device="cpu"),
                                    float(song.get("seconds") or 36000))
            job.update({"status": "done", "progress": 1.0, "words": words,
                        "lyrics": job.get("lyrics") or lyrics_from_words(words),
                        "device": (job.get("device") if options else _LAST_RUN.get("device")) or "cpu",
                        "compute": (job.get("compute") if options else _LAST_RUN.get("compute")) or "",
                        "language": (job.get("language") if options else _LAST_RUN.get("language")) or (language if language!="auto" else None)})
        except Exception as e:                                   # причина остаётся видимой пользователю
            job.update({"status": "error", "error": str(e) or type(e).__name__})
    threading.Thread(target=run, name="h3s-words-" + jid, daemon=True).start()
    return {"job_id": jid, "status": "running", "model": _WORDS_JOBS[jid].get("model") or "",
            "device": "cpu"}


def words_job_state(job_id):
    job = _WORDS_JOBS.get(job_id)
    if not job:
        return {"status": "unknown", "words": [], "lyrics": "", "error": "задание не найдено"}
    return {"status": job["status"], "words": job["words"], "lyrics": job["lyrics"],
            "error": job["error"], "progress": job.get("progress") or 0.0,
            "model": job.get("model") or "", "device": job.get("device") or job.get("device_hint") or "",
            "compute": job.get("compute") or "",
            "backend": job.get("backend") or ("faster-whisper " + (job.get("device") or "")),
            **{k:job[k] for k in ("cached","activity","rhythm","warnings","language","language_probability","asr_engine","asr_details") if k in job}}


import threading as _threading
_MODEL_LOCK = _threading.RLock()
_CPU_MODEL = None
_CPU_MODEL_KEY = None


def _cpu_threads():
    try:
        import psutil
        cores = psutil.cpu_count(logical=False) or os.cpu_count() or 2
    except ImportError:
        cores = os.cpu_count() or 2
    try:
        allowed = len(os.sched_getaffinity(0))
    except (AttributeError, OSError):
        allowed = os.cpu_count() or cores
    default = max(1, min(8, cores, max(1, allowed-2)))
    try:
        return max(1, min(allowed, int(os.environ.get("H3LAB_WHISPER_THREADS", default))))
    except (ValueError, TypeError):
        return default


def _load_whisper(path, dev, compute, device_index=0):
    global _CPU_MODEL, _CPU_MODEL_KEY
    from faster_whisper import WhisperModel
    threads = _cpu_threads() if dev == "cpu" else 0
    if dev != "cpu":
        return WhisperModel(path, device=dev, device_index=device_index, compute_type=compute, local_files_only=True,
                            cpu_threads=threads, num_workers=1)
    key = (os.path.realpath(path), compute, threads, _model_files(path))
    if _CPU_MODEL is None or _CPU_MODEL_KEY != key:
        _CPU_MODEL = None
        _CPU_MODEL_KEY = None
        _CPU_MODEL = WhisperModel(path, device=dev, compute_type=compute, local_files_only=True,
                                  cpu_threads=threads, num_workers=1)
        _CPU_MODEL_KEY = key
    return _CPU_MODEL


def transcribe_words(audio_path, language="auto", on_progress=None, device=None, batch=False):
    """Распознавание слов; `on_progress(0..1)` — доля обработанного аудио, чтобы UI не висел молча.

    Ничего не скачивает и не ходит в сеть: только локальная модель CTranslate2.
    """
    language=None if str(language or "").lower() in ("","auto") else str(language).lower()
    path = local_model_dir()
    if not path:
        raise FileNotFoundError(
            "Для точных пауз нужна локальная модель faster-whisper (CTranslate2). "
            "Установите её в ComfyUI/models/whisper/faster-whisper-tiny/model.bin "
            "и нажмите «Анализировать слова». Ничего не скачивается автоматически.")
    from faster_whisper import WhisperModel
    dev,compute="cpu","int8"
    with _MODEL_LOCK:
        model=_load_whisper(path,dev,compute)
        from . import h3s_whisper_audio as whisper_audio
        segments,info=whisper_audio.transcribe(model,audio_path,language=language,word_timestamps=True,beam_size=3,vad_filter=False)
        total=float(getattr(info,"duration",0) or 0)
        words=[]
        for seg in segments:
            words.extend({"start":float(w.start),"end":float(w.end),"word":w.word}
                         for w in (seg.words or []) if w.start is not None and w.end is not None)
            if on_progress and total>0:on_progress(min(.99,float(getattr(seg,"end",0) or 0)/total))
        if on_progress:on_progress(1.)
        _LAST_RUN.clear()
        _LAST_RUN.update({"device":"cpu","compute":"int8","audio_seconds":round(total,1),
            "cpu_threads":_cpu_threads(),"warnings":[] if words else ["No words recognized; vocal pauses are unverified"],
            "language":getattr(info,"language",None) or language,
            "language_probability":getattr(info,"language_probability",None)})
        return words
