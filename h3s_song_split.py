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
    """Return the real gap between adjacent words around a proposed edit point."""
    if not words:
        return {"safe": False, "gap": 0.0, "before": "", "after": "", "reason": "Нет меток слов"}
    starts = [w["start"] for w in words]
    i = bisect.bisect_right(starts, at)
    previous = words[i - 1] if i else None
    upcoming = words[i] if i < len(words) else None
    if previous is None or upcoming is None:
        return {"safe": False, "gap": 0.0, "before": previous["word"] if previous else "",
                "after": upcoming["word"] if upcoming else "",
                "reason": "Нет пары слов по обе стороны границы"}
    gap = max(0.0, upcoming["start"] - previous["end"])
    safe = previous["end"] + 0.02 <= at <= upcoming["start"] - 0.02 and gap >= min_pause
    return {"safe": bool(safe), "gap": round(gap, 3),
            "before": previous["word"], "after": upcoming["word"],
            "reason": "" if safe else ("Граница задевает слово" if previous["end"] > at
                                       else "Пауза короче заданной")}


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
                  fps=24, manual=None):
    """Partition 17-frame blocks; prefer edits inside verified vocal pauses.

    Dynamic programming over all legal H3 grid positions ensures that fixing one
    edit cannot accidentally create an undersized/over-budget neighbouring clip.
    """
    total_blocks, parts = int(total_blocks), int(parts)
    manual_at = _manual_blocks(manual, parts, total_blocks, fps)
    if parts == 1:
        return [total_blocks]
    ideal = total_blocks / parts
    if parts * min_blocks > total_blocks or parts * limit < total_blocks:
        raise ValueError("Серия: невозможно уложить отрезки в ограничения H3")
    seam_penalties = {}
    if words:
        # границы перебираются и на самом конце (pos == total_blocks), иначе KeyError на последней точке
        for pos in range(1, total_blocks + 1):
            gap = gap_at(words, pos * 17 / fps, min_pause)
            seam_penalties[pos] = (-12.0 - min(3.0, gap["gap"])) if gap["safe"] else 11.0
    dp = {(0, 0): (0.0, ())}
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
                cost = parent[0] + 2.5 * ((size - ideal) / max(ideal, 1)) ** 2
                if k < parts and words:
                    cost += seam_penalties[pos]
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


def local_model_dir():
    """Look only for an existing CTranslate2 Whisper model; never download one."""
    from . import h3s_models_dl as models_dl
    roots = models_dl._folder_roots("whisper")
    preferences = ("large-v3-turbo", "large-v3", "medium", "small", "base", "tiny")
    choices = [os.path.join(home, "faster-whisper-" + key) for key in preferences
               for home in roots] + list(roots)
    for home in roots:
        if os.path.isdir(home):
            for directory, dirs, _ in os.walk(home):
                choices.extend(os.path.join(directory, key) for key in dirs if key.lower() in {"faster-whisper-" + p for p in preferences})
    for path in choices:
        if all(os.path.isfile(os.path.join(path, name)) for name in ("model.bin", "config.json", "tokenizer.json")):
            return path
    for key in ("models--Systran--faster-whisper-small", "models--Systran--faster-whisper-base",
                "models--Systran--faster-whisper-tiny"):
        home = os.path.join(os.path.expanduser("~"), ".cache", "huggingface", "hub", key, "snapshots")
        if os.path.isdir(home):
            for snap in os.listdir(home):
                path = os.path.join(home, snap)
                if all(os.path.isfile(os.path.join(path, name)) for name in ("model.bin", "config.json", "tokenizer.json")):
                    return path
    return None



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
                     "matched": hits})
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


def start_words_job(song, language="ru"):
    """Запустить распознавание и сразу вернуть id задания (слова забираются опросом)."""
    import threading
    import uuid

    jid = uuid.uuid4().hex
    _WORDS_JOBS[jid] = {"status": "running", "words": [], "lyrics": "", "error": "", "progress": 0.0,
                        "at": __import__("time").time(), "model": os.path.basename(local_model_dir() or ""),
                        "device": os.environ.get("H3LAB_WHISPER_DEVICE") or "cpu", "compute": ""}
    from . import h3s_gen

    def run():
        job = _WORDS_JOBS[jid]
        try:
            path = h3s_gen.asset_path({"file": song["file"], "subfolder": song.get("subfolder") or "",
                                       "type": song.get("type") or "input"})
            def step(p):
                job["progress"] = max(0.0, min(1.0, float(p)))
            words = clean_words(transcribe_words(path, language=str(language or "ru"), on_progress=step),
                                float(song.get("seconds") or 36000))
            job.update({"status": "done", "progress": 1.0, "words": words,
                        "lyrics": lyrics_from_words(words),
                        "device": _LAST_RUN.get("device") or job.get("device") or "cpu",
                        "compute": _LAST_RUN.get("compute") or ""})
        except Exception as e:                                   # причина остаётся видимой пользователю
            job.update({"status": "error", "error": str(e) or type(e).__name__})
    threading.Thread(target=run, name="h3s-words-" + jid, daemon=True).start()
    return {"job_id": jid, "status": "running", "model": _WORDS_JOBS[jid].get("model") or "",
            "device": os.environ.get("H3LAB_WHISPER_DEVICE") or "cpu"}


def words_job_state(job_id):
    job = _WORDS_JOBS.get(job_id)
    if not job:
        return {"status": "unknown", "words": [], "lyrics": "", "error": "задание не найдено"}
    return {"status": job["status"], "words": job["words"], "lyrics": job["lyrics"],
            "error": job["error"], "progress": job.get("progress") or 0.0,
            "model": job.get("model") or "", "device": job.get("device") or job.get("device_hint") or "",
            "compute": job.get("compute") or "",
            "backend": "faster-whisper " + (job.get("device") or "")}


def transcribe_words(audio_path, language="ru", on_progress=None, device=None):
    """Распознавание слов; `on_progress(0..1)` — доля обработанного аудио, чтобы UI не висел молча.

    Ничего не скачивает и не ходит в сеть: только локальная модель CTranslate2.
    """
    path = local_model_dir()
    if not path:
        raise FileNotFoundError(
            "Для точных пауз нужна локальная модель faster-whisper (CTranslate2). "
            "Установите её в ComfyUI/models/whisper/faster-whisper-tiny/model.bin "
            "и нажмите «Анализировать слова». Ничего не скачивается автоматически.")
    from faster_whisper import WhisperModel
    dev = device or os.environ.get("H3LAB_WHISPER_DEVICE") or "cpu"
    compute = "float16" if dev == "cuda" else "int8"
    if dev == "cuda":
        try:
            import ctranslate2
            if not ctranslate2.get_cuda_device_count():
                dev, compute = "cpu", "int8"
        except Exception:                       # CUDA-сборки нет — молча остаёмся на CPU
            dev, compute = "cpu", "int8"
    model = WhisperModel(path, device=dev, compute_type=compute, local_files_only=True,
                         cpu_threads=None if dev == "cuda" else 2, num_workers=1)
    segments, info = model.transcribe(audio_path, language=language or None,
                                      word_timestamps=True, beam_size=3, vad_filter=False)
    total = float(getattr(info, "duration", 0) or 0)
    words, done = [], 0.0
    for seg in segments:
        words.extend({"start": float(w.start), "end": float(w.end), "word": w.word}
                     for w in (seg.words or []) if w.start is not None and w.end is not None)
        done = float(getattr(seg, "end", 0) or 0)
        if on_progress and total > 0:
            on_progress(min(0.99, done / total))
    if on_progress:
        on_progress(1.0)
    _LAST_RUN.update({"device": dev, "compute": compute, "audio_seconds": round(total, 1)})
    return words
