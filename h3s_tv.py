"""AI TV Studio: brands, scripted orders, batch scenes, overlays and playlists.

This module orchestrates ordinary H3ZeroStudio projects instead of duplicating the generation
engine: every scene of an order is a normal project (same preset, cache, takes, upscale), and the
studio only plans the script, submits the batch and assembles the result.
"""
import json, math, os, re, shutil, subprocess, time
import numpy as np

FPS = 24
GRID = 17                      # H3 packs frames as 17k+5
TRAINED = (124, 362)           # trained frame range of H3 (5.1–15.1 s at 24 fps)
PACE = {"calm": (204, 362), "medium": (124, 243), "fast": (124, 158)}
CTA_EVERY = 4                  # a CTA/loop slot after every N story scenes


# ------------------------------------------------------------------ storage
def root():
    """`output/h3labstudio/_tv` — brands, orders and rendered playlists."""
    try:
        import folder_paths
        base = folder_paths.get_output_directory()
    except Exception:
        base = os.path.join(os.getcwd(), "output")
    return os.path.join(base, "h3labstudio", "_tv")


def _dir(kind):
    p = os.path.join(root(), kind)
    os.makedirs(p, exist_ok=True)
    return p


def _load(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def _write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)
    return data


TRANS = {"а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "e", "ж": "zh", "з": "z",
         "и": "i", "й": "i", "к": "k", "л": "l", "м": "m", "н": "n", "о": "o", "п": "p", "р": "r", "с": "s",
         "т": "t", "у": "u", "ф": "f", "х": "h", "ц": "c", "ч": "ch", "ш": "sh", "щ": "sch", "ъ": "",
         "ы": "y", "ь": "", "э": "e", "ю": "yu", "я": "ya"}


def slug(text, fallback="item"):
    """ASCII id from a name: ids go into URLs, folder names and prompt client ids, so keep them safe."""
    raw = str(text or "").strip().lower()
    raw = "".join(TRANS.get(ch, ch) for ch in raw)
    s = re.sub(r"[^0-9a-z_-]+", "-", raw).strip("-")
    return (s or fallback)[:48]


# ------------------------------------------------------------------ brands
DEFAULT_BRAND = {
    "id": "", "name": "", "accent": "#3b5bdb", "logo": "", "logo_pos": "br", "logo_margin": 32,
    "logo_opacity": 0.9, "cta_text": "", "cta_seconds": 6, "style_prefix": "",
    "language": "ru", "casts": [], "scenes": [], "notes": "",
    "render": {},   # model/clip/vae/steps used for every scene of the order
}

DEFAULT_RENDER = {"model": "", "clip": "", "vae": "minimax_h3_video_vae_fp16.safetensors",
                  "audio_vae": "minimax_h3_audio_vae_fp32.safetensors", "width": 1344, "height": 768,
                  "steps": 8, "piflow_steps": 0, "sampler": "", "scheduler": "", "seed": 0,
                  "no_audio": False, "accel": {}}


def normalize_render(raw):
    out = dict(DEFAULT_RENDER)
    raw = raw or {}
    for k in out:
        if k in raw and raw[k] is not None:
            out[k] = raw[k]
    out["width"] = int(max(256, min(4096, float(out["width"] or 1344))))
    out["height"] = int(max(256, min(4096, float(out["height"] or 768))))
    out["steps"] = int(max(1, min(60, float(out["steps"] or 8))))
    out["piflow_steps"] = int(out["piflow_steps"] or 0)
    out["piflow_steps"] = out["piflow_steps"] if out["piflow_steps"] in (2, 4) else 0
    out["no_audio"] = bool(out["no_audio"])
    out["seed"] = int(out["seed"] or 0)
    return out


def normalize_brand(raw):
    b = dict(DEFAULT_BRAND)
    raw = raw or {}
    for k in b:
        if k in raw and raw[k] is not None:
            b[k] = raw[k]
    b["name"] = str(b["name"]).strip()[:80]
    b["id"] = slug(b["id"] or b["name"], "brand")
    b["accent"] = str(b["accent"])[:16]
    b["logo_pos"] = b["logo_pos"] if b["logo_pos"] in ("tl", "tr", "bl", "br") else "br"
    b["logo_margin"] = int(max(0, min(400, float(b["logo_margin"] or 0))))
    b["logo_opacity"] = float(max(0.0, min(1.0, float(b["logo_opacity"] if b["logo_opacity"] is not None else 0.9))))
    b["cta_seconds"] = float(max(0.0, min(60.0, float(b["cta_seconds"] or 0))))
    b["style_prefix"] = str(b["style_prefix"])[:600]
    b["language"] = str(b["language"] or "ru")[:8]
    b["casts"] = [str(x) for x in (b["casts"] or [])][:64]
    b["scenes"] = [str(x) for x in (b["scenes"] or [])][:128]
    b["cta_text"] = str(b["cta_text"])[:200]
    b["render"] = normalize_render(b.get("render"))
    return b


def brands():
    out = [_load(os.path.join(_dir("brands"), f), None) for f in sorted(os.listdir(_dir("brands")))
           if f.endswith(".json")]
    return [normalize_brand(b) for b in out if b]


def brand_get(bid):
    return next((b for b in brands() if b["id"] == bid), None)


def brand_save(raw):
    b = normalize_brand(raw)
    if not b["name"]:
        raise ValueError("AI TV: у бренда должно быть имя")
    _write(os.path.join(_dir("brands"), b["id"] + ".json"), b)
    return b


def brand_delete(bid):
    path = os.path.join(_dir("brands"), slug(bid) + ".json")
    if os.path.isfile(path):
        os.remove(path)
    return {"deleted": slug(bid)}


# ------------------------------------------------------------------ script planning
def snap(frames, low=None, high=None):
    """Snap a frame count to the H3 grid 17k+5 inside the trained range."""
    lo = TRAINED[0] if low is None else int(low)
    hi = TRAINED[1] if high is None else int(high)
    k = (int(frames) - 5) / GRID
    k = max((lo - 5) // GRID, min((hi - 5) // GRID, int(round(k))))
    return GRID * k + 5


def snap_down(frames, low=None, high=None):
    """Largest grid-legal scene length not exceeding `frames` (never above the trained range)."""
    lo = TRAINED[0] if low is None else int(low)
    hi = TRAINED[1] if high is None else int(high)
    k = (int(frames) - 5) // GRID
    k = max((lo - 5) // GRID, min((hi - 5) // GRID, k))
    return GRID * k + 5


def plan(minutes, pace="medium", cta_text="", language="ru", cta_seconds=None, cta_every=CTA_EVERY,
         mode="clips"):
    """Раскладка программы: сюжетные сцены на сетке H3 плюс рекламные вставки заданной длины.

    Сюжетная сцена живёт на сетке 17k+5 внутри обученного диапазона. Вставка — нет: это монтажный блок
    (логотип, текст, готовый ролик), H3 его не генерирует, поэтому её длина берётся ровно из `cta_seconds`,
    а не подгоняется под сетку. Итог программы точен: лишние кадры хвостовой сюжетной сцены срезаются при
    экспорте (`exported_frames`).

    `mode`: `clips` — каждая сцена самостоятельный проект, все связи cut, сводит их монтаж на экспорте.
    Связная история (extend между сценами) требует одного проекта с переносом латентов и появится вместе с
    интеграцией `h3s_series`: пока режим не реализован, порядок честнее отказать, чем ставить ложный extend.
    """
    if mode not in ("clips",):                     # shortcut: story mode ждёт интеграции h3s_series (этап 4)
        raise ValueError("AI TV: связная история делается через «Серию» (h3s_series) — режим ещё не подключён")
    total = int(round(float(minutes) * 60 * FPS))
    low, high = PACE.get(pace if pace in PACE else "medium", PACE["medium"])
    every = max(1, int(cta_every or CTA_EVERY))
    secs = float(DEFAULT_BRAND["cta_seconds"] if cta_seconds is None else (cta_seconds or 0))
    cta_frames = int(round(secs * FPS)) if (cta_text and secs > 0) else 0
    scenes, left, story, last_cta = [], total, 0, False
    while left > 0:
        # вставка идёт после каждых `every` сюжетных сцен, но не первой и не две подряд
        if cta_frames and story and not last_cta and story % every == 0 and left > cta_frames:
            scenes.append({"index": len(scenes), "kind": "cta", "frames": cta_frames,
                           "seconds": round(cta_frames / FPS, 3), "text": cta_text, "prompt": "", "cast": [],
                           "scene": "", "link": "cut", "generated": False, "grid": False})
            left -= cta_frames
            last_cta = True
            continue
        want = snap_down(max(left, TRAINED[0]), low, high)    # легальная сцена, хвост может выйти за бюджет
        scenes.append({"index": len(scenes), "kind": "story", "frames": int(want),
                       "seconds": round(want / FPS, 3), "text": "", "prompt": "", "cast": [], "scene": "",
                       # в режиме клипов продолжения между проектами нет: связь cut — это правда
                       "link": "cut",                  # сцены независимы: продолжения между проектами нет
                       "generated": True, "grid": True})
        left -= want
        story += 1
        last_cta = False
    for s in scenes:
        s["language"] = language
        s["mode"] = mode
    return scenes


def exported_frames(scenes, total=None):
    """Frame counts actually delivered: the last scene is cut at the order's exact frame budget."""
    budget = int(total) if total else sum(s["frames"] for s in scenes)
    out, done = [], 0
    for s in scenes:
        n = min(int(s["frames"]), max(0, budget - done))
        out.append(n)
        done += n
    return out


def order_create(name, brand_id, minutes, pace="medium", cast=None, prompt_prefix="", cta_every=CTA_EVERY,
                 mode="clips", idea=""):
    b = brand_get(brand_id)
    if not b:
        raise ValueError("AI TV: бренд не найден: " + str(brand_id))
    text = b.get("cta_text") or ""
    cta_seconds = float(b.get("cta_seconds") or 0)
    scenes = plan(minutes, pace, text, b.get("language", "ru"), cta_seconds=cta_seconds,
                  cta_every=cta_every, mode=mode)
    prefix = (b.get("style_prefix") or "") + (" " + prompt_prefix if prompt_prefix else "")
    cast_ids = [str(c) for c in (cast or b.get("casts") or [])]
    for s in scenes:
        s["cast"] = list(cast_ids)
        s["prompt"] = s["text"]                  # у вставки текст и есть её монтажная надпись
    actual = round(sum(s["frames"] for s in scenes) / FPS, 3)
    order = {"id": slug(name, "order") + "-" + str(int(time.time()))[-5:], "name": str(name or "")[:80],
             "brand": b["id"], "minutes": float(minutes), "pace": pace, "scenes": scenes,
             "mode": mode, "cta_seconds": cta_seconds, "cta_every": int(cta_every or CTA_EVERY),
             "actual_seconds": actual, "frames_total": int(sum(s["frames"] for s in scenes)),
             "frames_requested": int(round(float(minutes) * 60 * FPS)),
             "idea": str(idea or name or "")[:2000], "cast": cast_ids, "style_prefix": prefix,
             "created": time.time(), "status": "draft", "playlist": [], "dupes": []}
    _write(os.path.join(_dir("orders"), order["id"] + ".json"), order)
    write_prompts(order, b, fetch=None)          # шаблон сразу: сцена без промта не уходит в очередь
    order_update(order)
    return order


def order_from_scenes(name, brand_id, scenes, assets=None, kind="splice", source=""):
    """An order whose scenes are given as they are (a splice plan of one reference video), not planned by minutes.

    `assets` travels with the order: every scene's `refs` point into it, so `_project_for_scene` gives the
    scene its motion-reference video (or its pictures) without touching the rest of the pipeline.
    """
    b = brand_get(brand_id)
    if not b:
        raise ValueError("AI TV: бренд не найден: " + str(brand_id))
    if not scenes:
        raise ValueError("AI TV: в заказе нет сцен")
    frames = int(sum(int(s.get("frames") or 0) for s in scenes))
    order = {"id": slug(name, "splice") + "-" + str(int(time.time()))[-5:], "name": str(name or "")[:80],
             "brand": b["id"], "kind": kind, "pace": "", "minutes": round(frames / FPS / 60.0, 3),
             "scenes": [dict(s, index=i) for i, s in enumerate(scenes)],
             "assets": list(assets or []), "source": source,
             "actual_seconds": round(frames / FPS, 3), "frames_total": frames, "frames_requested": frames,
             # что реально видно в программе: кадры, повторяющие конец предыдущего шота, в неё не входят,
             # а хвост сетки (trim_tail) к видимым не относится — он лишь срезает лишнее у файла
             "visible_frames": sum(int(s.get("frames") or 0) - int(s.get("trim_head") or 0) for s in scenes),
             "created": time.time(), "status": "draft", "playlist": [], "dupes": []}
    _write(os.path.join(_dir("orders"), order["id"] + ".json"), order)
    return order


def orders():
    out = [_load(os.path.join(_dir("orders"), f), None) for f in sorted(os.listdir(_dir("orders")))
           if f.endswith(".json")]
    return [o for o in out if o]


def order_get(oid):
    return _load(os.path.join(_dir("orders"), slug(oid) + ".json"), None)


def order_delete(oid):
    path = os.path.join(_dir("orders"), slug(oid) + ".json")
    if os.path.isfile(path):
        os.remove(path)
    return {"deleted": slug(oid)}


def order_update(order):
    return _write(os.path.join(_dir("orders"), slug(order["id"]) + ".json"), order)


def scene_project_id(order_id, index):
    return f"tv_{slug(order_id)}_{index:02d}"


# ------------------------------------------------------------------ duplicates
def dhash(path, samples=4, size=8):
    """Perceptual hash of a video: 64-bit dHash per sampled frame, averaged bit by bit."""
    try:
        import cv2
    except ImportError:
        return None
    cap = cv2.VideoCapture(str(path))
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) or 0
    bits, levels = [], []
    try:
        for k in range(samples):
            cap.set(cv2.CAP_PROP_POS_FRAMES, int(total * (k + 1) / (samples + 1)) if total else k)
            ok, frame = cap.read()
            if not ok:
                continue
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            small = cv2.resize(gray, (size + 1, size), interpolation=cv2.INTER_AREA)
            bits.append((small[:, 1:] > small[:, :-1]).astype(np.uint8).ravel())
            levels.append(float(small.mean()))
    finally:
        cap.release()
    if not bits:
        return None
    mean = np.mean(np.stack(bits), axis=0)
    luma = int(np.clip(np.mean(levels) if levels else 0, 0, 255))   # flat scenes differ by brightness alone
    return "".join("1" if v >= 0.5 else "0" for v in mean) + format(luma, "08b")


def hamming(a, b):
    return sum(1 for x, y in zip(a, b) if x != y)


def dupes(paths, threshold=6):
    """Groups of videos that look the same (dHash distance ≤ threshold, 64 bits)."""
    hashes = {p: dhash(p) for p in paths}
    used, groups = set(), []
    keys = [p for p in paths if hashes.get(p)]
    for i, a in enumerate(keys):
        if a in used:
            continue
        group = [a]
        for b in keys[i + 1:]:
            if b in used:
                continue
            if hamming(hashes[a], hashes[b]) <= threshold:
                group.append(b); used.add(b)
        if len(group) > 1:
            groups.append({"distance": min(hamming(hashes[group[0]], hashes[x]) for x in group[1:]),
                           "files": group})
        used.add(a)
    return {"checked": len(keys), "groups": groups}


# ------------------------------------------------------------------ overlays, loops, playlists
_FFMPEG = None


def ffmpeg():
    """FFmpeg без системного PATH: imageio_ffmpeg из ComfyUI, потом ffmpeg-bin рядом с python, потом PATH.

    На этой машине ffmpeg лежит внутри python_embeded, и в PATH процесса ComfyUI его нет: вызов `ffmpeg`
    по имени работал только в терминале разработчика, а из ноды — нет.
    """
    global _FFMPEG
    if _FFMPEG and os.path.isfile(_FFMPEG):
        return _FFMPEG
    import sys
    cands = [os.environ.get("H3LAB_FFMPEG") or ""]
    try:
        import imageio_ffmpeg
        cands.append(imageio_ffmpeg.get_ffmpeg_exe())
    except Exception:
        pass
    for base in (os.path.join(os.path.dirname(os.path.dirname(sys.executable)), "ffmpeg-bin"),
                 os.path.join(os.path.dirname(sys.executable), "ffmpeg-bin"),
                 os.environ.get("COMFYUI_PATH") or "", os.path.dirname(sys.executable)):
        if not base:
            continue
        for name in ("ffmpeg.exe", "ffmpeg"):
            cands.append(os.path.join(base, name))
            cands.append(os.path.join(base, "bin", name))
    cands.append(shutil.which("ffmpeg") or "")
    for c in cands:
        if c and os.path.isfile(c):
            _FFMPEG = c
            return c
    raise RuntimeError("AI TV: FFmpeg не найден — задайте H3LAB_FFMPEG или установите imageio-ffmpeg")


def probe(path):
    """Метаданные файла без системного ffprobe: длительность, размер, fps и наличие звука (PyAV)."""
    path = str(path)
    if not os.path.isfile(path):
        raise FileNotFoundError("AI TV: файл не найден: " + path)
    try:
        import av
    except ImportError:                                     # очень старый образ без PyAV
        return _probe_ffmpeg(path)
    with av.open(path) as c:
        v = next((s for s in c.streams if s.type == "video"), None)
        if v is None:
            raise ValueError("AI TV: в файле нет видеодорожки: " + path)
        fps = float(v.average_rate) if v.average_rate else float(FPS)
        secs = 0.0
        if v.duration and v.time_base:
            secs = float(v.duration * v.time_base)
        elif c.duration:
            secs = float(c.duration) / 1_000_000.0
        elif getattr(v, "frames", 0):
            secs = float(v.frames) / fps
        return {"seconds": round(secs, 3), "width": int(v.codec_context.width),
                "height": int(v.codec_context.height), "fps": round(fps, 3),
                "has_audio": any(s.type == "audio" for s in c.streams),
                "vcodec": str(v.codec_context.name)}


def _probe_ffmpeg(path):
    """Фallback без PyAV: разбираем `ffmpeg -i` (ffprobe не нужен)."""
    import re as _re
    out = subprocess.run([ffmpeg(), "-hide_banner", "-i", str(path)], capture_output=True, text=True,
                         errors="replace").stderr
    d = _re.search(r"Duration:\s*(\d+):(\d+):(\d+\.\d+)", out)
    v = _re.search(r"Video:.*?(\d{2,5})x(\d{2,5})", out)
    f = _re.search(r"(\d+(?:\.\d+)?)\s*fps", out)
    if not d or not v:
        raise ValueError("AI TV: не удалось прочитать файл: " + str(path))
    secs = int(d.group(1)) * 3600 + int(d.group(2)) * 60 + float(d.group(3))
    return {"seconds": round(secs, 3), "width": int(v.group(1)), "height": int(v.group(2)),
            "fps": round(float(f.group(1)) if f else FPS, 3),
            "has_audio": bool(_re.search(r"Audio:", out)), "vcodec": ""}


def _export(out, build, minimum=0.1):
    """Сборка во временный файл и атомарная замена: под готовым именем не бывает недописанного видео."""
    out = str(out)
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    tmp = out + ".part.mp4"
    if os.path.exists(tmp):
        os.remove(tmp)
    try:
        build(tmp)
        info = probe(tmp)                                   # проверка перед отметкой «Готово»
        if info["seconds"] < minimum:
            raise ValueError(f"AI TV: экспорт короче {minimum:.1f} с: {info['seconds']:.2f}")
        os.replace(tmp, out)
        return info
    except Exception:
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass
        raise


def overlay_cmd(video, out, brand, logo=None, seconds=None):
    """ffmpeg command: logo (PNG) + CTA text over the finished MP4. No re-generation involved."""
    b = normalize_brand(brand)
    pos, m = b["logo_pos"], b["logo_margin"]
    x = f"{m}" if pos in ("tl", "bl") else f"main_w-overlay_w-{m}"
    y = f"{m}" if pos in ("tl", "tr") else f"main_h-overlay_h-{m}"
    inputs, vf = ["-i", str(video)], []
    base = "[0:v]"
    if logo and os.path.isfile(str(logo)):
        inputs += ["-i", str(logo)]
        vf.append(f"[1:v]format=rgba,colorchannelmixer=aa={b['logo_opacity']:.2f}[lg]")
        vf.append(f"[0:v][lg]overlay=x={x}:y={y}[o0]")
        base = "[o0]"
    if b["cta_text"]:
        txt = b["cta_text"].replace("\\", "").replace(":", "\\:").replace("'", "")
        enable = ""
        if seconds:
            enable = f":enable='between(t,{max(0.0, float(seconds[0])):.3f},{float(seconds[1]):.3f})'"
        vf.append(f"{base}drawtext=text='{txt}':fontsize=42:fontcolor=white:box=1:boxcolor=black@0.45:"
                  f"boxborderw=16:x=(w-text_w)/2:y=h-text_h-64{enable}[v]")
        base = "[v]"
    if not vf:
        vf.append("[0:v]null[v]")
        base = "[v]"
    return [ffmpeg(), "-v", "error", "-y", *inputs, "-filter_complex", ";".join(vf),
            "-map", base, "-map", "0:a?", "-c:v", "libx264", "-crf", "18", "-preset", "veryfast",
            "-c:a", "copy", "-movflags", "+faststart", str(out)]


def overlay_export(video, out, brand, logo=None, seconds=None):
    """Логотип и текст на готовый клип: сборка атомарная, длительность сверяется с исходником."""
    want = probe(video)["seconds"]
    def build(tmp):
        cmd = overlay_cmd(video, tmp, brand, logo, seconds)
        subprocess.run(cmd, check=True, capture_output=True)
    info = _export(out, build, minimum=max(0.1, want * 0.9))
    return {"ok": True, "file": str(out), "seconds": info["seconds"], "source_seconds": want}


def loop_export(video, out, crossfade=0.4):
    """Бесшовная петля: последние кадры переходят в первые, а не в самих себя.

    Сцена разрезается на три части: голова [0, c), тело [c, D-c) и хвост [D-c, D). Хвост и голова
    сливаются кроссфейдом, и результат играется как «стык + тело». Конец тела — тот же кадр, с которого
    начинается стык, поэтому переход петли не виден. Длительность становится D − c: кроссфейд съедает
    долю секунды, зато стык настоящий. Звук зацикливается так же (acrossfade), иначе на петле слышен щелчок.
    """
    info = probe(video)
    dur, c = float(info["seconds"]), float(crossfade)
    if dur <= 2 * c + 0.2:
        raise ValueError(f"AI TV: клип {dur:.2f} с слишком короткий для петли с переходом {c:.2f} с")
    a, b = dur - c, c
    rate = f"{float(info['fps'] or FPS):g}"                 # xfade требует постоянный fps у обоих входов
    vf = (f"[0:v]trim=start={b:.3f}:end={a:.3f},setpts=PTS-STARTPTS,fps={rate}[body];"
          f"[0:v]trim=start={a:.3f},setpts=PTS-STARTPTS,fps={rate}[tail];"
          f"[0:v]trim=end={b:.3f},setpts=PTS-STARTPTS,fps={rate}[head];"
          f"[tail][head]xfade=transition=fade:duration={b:.3f}:offset=0[seam];"
          f"[seam][body]concat=n=2:v=1:a=0,format=yuv420p[v]")
    fc = vf
    maps = ["-map", "[v]"]
    if info["has_audio"]:
        fc += (f";[0:a]atrim=start={b:.3f}:end={a:.3f},asetpts=PTS-STARTPTS[ab];"
               f"[0:a]atrim=start={a:.3f},asetpts=PTS-STARTPTS[at];"
               f"[0:a]atrim=end={b:.3f},asetpts=PTS-STARTPTS[ah];"
               f"[at][ah]acrossfade=d={b:.3f}[as];"
               f"[as][ab]concat=n=2:v=0:a=1[a]")
        maps += ["-map", "[a]", "-c:a", "aac", "-b:a", "192k"]

    def build(tmp):
        subprocess.run([ffmpeg(), "-v", "error", "-y", "-i", str(video), "-filter_complex", fc, *maps,
                        "-c:v", "libx264", "-crf", "18", "-preset", "veryfast", "-movflags", "+faststart",
                        tmp], check=True, capture_output=True)

    got = _export(out, build, minimum=max(0.1, a * 0.5))
    return {"ok": True, "file": str(out), "seconds": got["seconds"], "source_seconds": dur,
            "crossfade": b}


def playlist_export(videos, out, width=None, height=None, fps=FPS):
    """Сборка программы из готовых клипов с приведением к одному холсту.

    concat с `-c copy` требует одинаковых кодеков, размеров, fps и наличия звука у всех входов — на реальных
    заказах это не так (часть сцен сгенерирована без звука, у старых роликов другой размер). Поэтому каждый
    вход масштабируется с полями до общего кадра, приводится к одному fps и 48 кГц стерео, а клипу без
    звука подставляется тишина: concat получает однородные потоки и перекодируется один раз.
    """
    files = [str(v) for v in (videos or []) if v and os.path.isfile(str(v))]
    if not files:
        raise ValueError("AI TV: нечего собирать — нет готовых клипов")
    infos = [probe(f) for f in files]
    W = int(width or infos[0]["width"]) // 2 * 2
    H = int(height or infos[0]["height"]) // 2 * 2
    rate = float(fps or infos[0]["fps"] or FPS)
    inputs, chains, pairs, idx, changed = [], [], [], 0, []
    for k, (f, inf) in enumerate(zip(files, infos)):
        inputs += ["-i", f]
        vi = idx
        idx += 1
        chains.append(f"[{vi}:v]scale={W}:{H}:force_original_aspect_ratio=decrease,"
                      f"pad={W}:{H}:(ow-iw)/2:(oh-ih)/2:color=black,setsar=1,fps={rate:g},format=yuv420p[v{k}]")
        if inf["has_audio"]:
            chains.append(f"[{vi}:a]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo[a{k}]")
        else:
            inputs += ["-f", "lavfi", "-t", f"{max(0.1, inf['seconds']):.3f}", "-i", "anullsrc=r=48000:cl=stereo"]
            chains.append(f"[{idx}:a]aformat=sample_fmts=fltp:channel_layouts=stereo[a{k}]")
            idx += 1
        pairs.append(f"[v{k}][a{k}]")
        if (inf["width"], inf["height"]) != (W, H) or abs(float(inf["fps"] or 0) - rate) > 0.01 \
                or not inf["has_audio"]:
            changed.append(os.path.basename(f))
    chains.append("".join(pairs) + f"concat=n={len(files)}:v=1:a=1[vo][ao]")

    def build(tmp):
        subprocess.run([ffmpeg(), "-v", "error", "-y", *inputs, "-filter_complex", ";".join(chains),
                        "-map", "[vo]", "-map", "[ao]", "-c:v", "libx264", "-crf", "18", "-preset", "veryfast",
                        "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", tmp],
                       check=True, capture_output=True)

    got = _export(out, build, minimum=0.1)
    return {"ok": True, "file": str(out), "clips": len(files), "seconds": got["seconds"],
            "canvas": [W, H], "fps": rate, "normalized": changed}


def scene_key(order, brand, scene):
    """Ключ актуальности результата: промт, кадры, референсы, модель и параметры сцены.

    Сцена, у которой ключ не совпадает с сохранённым, считается устаревшей — её файл мог быть снят с другими
    настройками, и для заказа это уже не «готово».
    """
    import hashlib
    r = normalize_render(brand.get("render"))
    payload = {"prompt": scene.get("prompt") or "", "frames": int(scene.get("frames") or 0),
               "parts": [[str(p.get("prompt") or ""), int(p.get("frames") or 0)]
                         for p in (scene.get("parts") or [])],
               "refs": [str(x) for x in (scene.get("refs") or [])], "seed": int(r["seed"]) + int(scene["index"]),
               "render": {k: r[k] for k in ("model", "clip", "vae", "audio_vae", "width", "height", "steps",
                                            "piflow_steps", "sampler", "scheduler", "no_audio")},
               "brand": brand.get("id") or "", "style": brand.get("style_prefix") or ""}
    return hashlib.sha1(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]


def valid_scene_file(scene, path):
    """Готовность — это целый файл нужной длины с видеодорожкой, а не просто существование имени."""
    if not path or not os.path.isfile(str(path)):
        return False
    try:
        info = probe(path)
    except Exception:
        return False
    if not info.get("seconds"):
        return False
    want = float(scene.get("seconds") or 0)
    return not want or abs(float(info["seconds"]) - want) <= max(0.5, want * 0.1)


def still_queued(prompt_id, port):
    """Задание всё ещё в очереди или в истории ComfyUI — второй раз его не отправляем."""
    import urllib.request, urllib.error
    for url in (f"http://127.0.0.1:{port}/history/{prompt_id}", f"http://127.0.0.1:{port}/queue"):
        try:
            with urllib.request.urlopen(url, timeout=5) as f:
                body = json.loads(f.read() or b"{}")
        except (urllib.error.HTTPError, OSError, ValueError):
            return False
        if prompt_id in json.dumps(body):
            return True
    return False


def scene_media(order):
    """Finished scene files of an order, in scene order (from the pack's project folders)."""
    try:
        import folder_paths
        base = os.path.join(folder_paths.get_output_directory(), "h3labstudio")
    except Exception:
        base = os.path.join(os.getcwd(), "output", "h3labstudio")
    out = []
    for s in order.get("scenes", []):
        pid = scene_project_id(order["id"], s["index"])
        folder = os.path.join(base, pid)
        files = sorted((f for f in os.listdir(folder) if f.startswith("full_") and f.endswith(".mp4")),
                       key=lambda n: os.path.getmtime(os.path.join(folder, n))) if os.path.isdir(folder) else []
        out.append(os.path.join(folder, files[-1]) if (files and s.get("generated", True)) else None)
    return out


def _project_for_scene(order, brand, scene):
    """A normal pack project for one scene, so cache/takes/upscale keep working."""
    pid = scene_project_id(order["id"], scene["index"])
    r = normalize_render(brand.get("render"))
    parts = scene.get("parts") or []
    if parts:
        # Шот, разбитый из-за бюджета токенов, — ОДИН проект с несколькими отрезками: продолжение здесь
        # настоящее (H3 переносит латенты через перекрытие), а не запись link: extend между проектами.
        segments = []
        for k, p in enumerate(parts):
            cont = bool(k and int(p.get("overlap") or 0))
            seg = {"id": f"s{k + 1}", "name": f'{scene["kind"]} {scene["index"] + 1}.{k + 1}',
                   "frames": int(p["frames"]), "prompt": str(p.get("prompt") or scene.get("prompt") or ""),
                   "refs": list(p.get("refs") or scene.get("refs") or []), "gap": 0,
                   "link": "extend" if cont else "cut"}
            if cont:
                seg["overlap_blocks"] = 1
            segments.append(seg)
    else:
        segments = [{"id": "s1", "name": f'{scene["kind"]} {scene["index"] + 1}', "frames": int(scene["frames"]),
                     "prompt": scene.get("prompt") or "", "refs": list(scene.get("refs") or []), "link": "cut",
                     "gap": 0, **({"overlap": int(scene["overlap"])} if scene.get("overlap") else {})}]
    budget = int(order.get("frames_requested") or 0)
    before = sum(int(s["frames"]) for s in order.get("scenes", []) if s["index"] < scene["index"])
    end = max(0, min(int(scene["frames"]), budget - before)) if budget else 0
    timeline = sum(int(s["frames"]) for s in segments)      # сетка может быть длиннее шота на хвост
    settings = {"model_preset": "tv", "seed": r["seed"] + int(scene["index"]), "auto_random_seed": False,
                "fps": FPS, "quality": "final", "final_mode": "full", "steps": r["steps"],
                "piflow_steps": r["piflow_steps"], "cfg": 1, "sampler": r["sampler"] or "", "scheduler":
                r["scheduler"] or "", "res_mode": "custom", "width": r["width"], "height": r["height"],
                "continuation_method": "overlap", "continuity_ref": False, "level_lock": False,
                "cache": True, "resume_only": False, "preview_suppress": True, "verbose_log": True,
                "accel": r.get("accel") or {}}
    preset = {"id": "tv", "name": brand["name"], "base": "unet", "model": r["model"], "dtype": "default",
              "clip": r["clip"], "vae": r["vae"], "audio_vae": r["audio_vae"], "loras": []}
    cards = cast_cards(order)
    if cards["refs"]:                              # персонажи заказа едут на отрезок как ссылки на карточки
        segments[0]["cards"] = [dict(c) for c in cards["refs"]]
    return {"version": 1, "id": pid, "name": f'{order["id"]} · {scene["index"] + 1}', "settings": settings,
            "model_presets": {"tv": preset}, "assets": list(order.get("assets") or []), "segments": segments,
            "cards": {k: dict(v) for k, v in cards["snaps"].items()},
            "end_mode": "fixed" if end and end < timeline else "auto",
            "end": int(end if end and end < timeline else 0),
            "audio": {"clips": [], "video_volume": 0.0 if r["no_audio"] else 1.0, "input_ref": None},
            "run": {"operation": "full", "export_stream": True, "no_audio": bool(r["no_audio"]),
                    "export_colour": False}}


def series_plan(order, brand):
    """Заказ в терминах «Серии»: раскладка отрезков, которую понимают писатель и шаблон.

    Второго сценариста нет: `h3s_series` уже умеет и задание модели (идея, роли отрезков, референсы,
    контракт формата), и шаблонную рыбу на случай, когда модель недоступна. AI TV только переводит свой
    план в его вид — каждая сцена здесь самостоятельный отрезок (link cut, без перекрытия), потому что
    между независимыми проектами продолжения не бывает.
    """
    r = normalize_render(brand.get("render"))
    story = [s for s in order.get("scenes", []) if s.get("generated", True)]
    beats = []
    for k, s in enumerate(story):
        frames = int(s["frames"])
        beats.append({"index": k, "frames": frames, "new_frames": frames,
                      "seconds": round(frames / FPS, 3),
                      "role": "начало ролика" if k == 0 else ("финал" if k == len(story) - 1 else "развитие"),
                      "overlap": 0, "overlap_blocks": 0, "link": "cut", "new_scene": True, "tokens": 0})
    return {"idea": str(order.get("idea") or order.get("name") or ""),
            "seconds": round(sum(b["seconds"] for b in beats), 3),
            "frames": sum(b["frames"] for b in beats), "width": int(r["width"]), "height": int(r["height"]),
            "budget": None, "limit_blocks": 0, "overlap_blocks": 0, "cut_every": 1,
            "beats": beats, "over_budget": []}


def write_prompts(order, brand, fetch=None, only=None, previous_prompt="", extra=""):
    """Промты сцен пишет «Серия», а не AI TV: у каждой сцены свой текст, вставки не трогаем.

    `fetch` — вызов модели (None = шаблон). Возвращает, сколько сцен получило текст и откуда он взялся,
    чтобы UI мог честно сказать «моделью» или «шаблоном, потому что модель молчала».
    """
    from . import h3s_series as series
    plan_ = series_plan(order, brand)
    if not plan_["beats"]:
        return {"written": 0, "used": "none", "error": "", "story_scenes": 0}
    story = [s for s in order.get("scenes", []) if s.get("generated", True)]
    got = series.write_series(plan_, fetch=fetch, style=str(order.get("style_prefix")
                                                           or brand.get("style_prefix") or ""),
                              refs=[], language=str(brand.get("language") or "ru"), extra=extra,
                              only=only, previous_prompt=previous_prompt)
    segs = list(((got.get("written") or {}).get("segments")) or [])
    used = 0
    for seg in segs:
        i = int(seg.get("index") or 0)
        if not (0 <= i < len(story)):
            continue
        text = str(seg.get("prompt") or "").strip()
        if not text:
            continue
        previous = str(story[i].get("prompt") or "")
        story[i]["prompt"] = text
        story[i]["note"] = str(seg.get("note") or "")
        story[i]["draft"] = str(seg.get("note") or "").startswith("шаблон")
        story[i]["source"] = "template" if story[i]["draft"] else "llm"
        if text != previous:                       # новая правка требует нового утверждения
            story[i]["approved"] = False
        story[i]["blocked"] = scene_block_reason(story[i])
        used += 1
    if used and order.get("id"):                # промты сохраняем сами: их ждёт и очередь, и перезапуск UI
        order_update(order)
    return {"written": used, "used": got.get("used") or "template", "error": got.get("error") or "",
            "story_scenes": len(story)}


def cast_cards(order):
    """Карточки персонажей заказа → ссылки на отрезки и снимки в проект, которыми пользуется генерация."""
    ids = [str(c) for c in (order.get("cast") or []) if str(c).strip()]
    if not ids:
        return {"refs": [], "snaps": {}, "missing": []}
    from . import h3s_chars, h3s_core as core
    try:
        known = {str(c.get("id")): c for c in (h3s_chars.scan() or [])}
    except Exception:
        known = {}
    refs = core.normalize_card_refs([{"id": i} for i in ids])
    snaps = {c["id"]: known[c["id"]] for c in refs if c["id"] in known}
    return {"refs": [c for c in refs if c["id"] in snaps], "snaps": snaps,
            "missing": [c["id"] for c in refs if c["id"] not in known]}


def cta_card(order, brand, out=None, text=None, seconds=None, logo=None):
    """Рекламная вставка без генерации: кадр бренда с логотипом и текстом на заданное время.

    Вставка — монтажный блок: H3 её не рисует, поэтому она не занимает очередь, не тратит GPU и всегда
    ровно той длины, что задана в бренде. Тишина в дорожке нужна, чтобы монтаж склеил её с готовыми сценами.
    """
    b = normalize_brand(brand)
    r = normalize_render(brand.get("render"))
    secs = float(seconds if seconds is not None else (order.get("cta_seconds") or b["cta_seconds"] or 0))
    if secs <= 0:
        raise ValueError("AI TV: у рекламной вставки нет длительности (cta_seconds в бренде)")
    txt = str(text if text is not None else (b.get("cta_text") or "")).strip()
    W, H = int(r["width"]) // 2 * 2, int(r["height"]) // 2 * 2
    out = out or os.path.join(_dir("export"), f"{slug(order['id'])}-cta-{int(secs * 100):04d}.mp4")
    inputs = ["-f", "lavfi", "-t", f"{secs:.3f}", "-i", f"color=c=0x14151a:s={W}x{H}:r={FPS}"]
    vf, base = [], "[0:v]"
    logo = logo or b.get("logo") or ""
    if logo and os.path.isfile(str(logo)):
        inputs += ["-i", str(logo)]
        vf.append(f"[1:v]format=rgba,colorchannelmixer=aa={b['logo_opacity']:.2f}[lg]")
        vf.append(f"[0:v][lg]overlay=x=(main_w-overlay_w)/2:y=(main_h-overlay_h)/3[o0]")
        base = "[o0]"
    if txt:
        safe = txt.replace("\\", "").replace(":", "\\:").replace("'", "")
        vf.append(f"{base}drawtext=text='{safe}':fontsize=52:fontcolor=white:box=1:boxcolor=black@0.35:"
                  f"boxborderw=22:x=(w-text_w)/2:y=h*0.62[v]")
        base = "[v]"
    if not vf:
        vf.append("[0:v]null[v]")
        base = "[v]"

    # Аудиовход идёт последним, и его номер зависит от логотипа: жёсткий «1:a» ломался на карточке с PNG
    # («Stream map '1:a' matches no streams»), потому что логотип занимал вход номер один.
    audio_input = inputs.count("-i")

    def build(tmp):
        subprocess.run([ffmpeg(), "-v", "error", "-y", *inputs, "-f", "lavfi", "-t", f"{secs:.3f}",
                        "-i", "anullsrc=r=48000:cl=stereo", "-filter_complex", ";".join(vf),
                        "-map", base, "-map", f"{audio_input}:a", "-c:v", "libx264", "-crf", "18", "-preset", "veryfast",
                        "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k", "-shortest",
                        "-movflags", "+faststart", tmp], check=True, capture_output=True)

    info = _export(out, build, minimum=max(0.1, secs * 0.9))
    return {"ok": True, "file": str(out), "seconds": info["seconds"], "text": txt}


def trim_clip(path, out, head_frames=0, tail_frames=0):
    """Клип без служебных кадров: срезать начало и конец на заданное число кадров (сетка H3/перекрытия).

    Сцены AI TV — независимые проекты, поэтому общие кадры стыка (перекрытие шотов) и хвост сетки
    последней части существуют в файле, но в программе их быть не должно: иначе граница шота повторяет
    кадры дважды. Режем по кадрам, а не по секундам, чтобы стык остался точным.
    """
    path = str(path)
    info = probe(path)
    total = int(round(float(info["seconds"]) * float(info["fps"] or FPS)))
    head = max(0, int(head_frames or 0))
    tail = max(0, int(tail_frames or 0))
    if head + tail >= total - 1:
        raise ValueError("AI TV: срезать больше, чем есть в клипе")
    if not head and not tail:
        return {"ok": True, "file": path, "seconds": info["seconds"], "trimmed": False}
    keep = total - head - tail

    def build(tmp):
        subprocess.run([ffmpeg(), "-v", "error", "-y", "-i", path, "-filter_complex",
                        f"[0:v]trim=start_frame={head}:end_frame={head + keep},setpts=PTS-STARTPTS[v]",
                        "-map", "[v]", "-map", "0:a?", "-c:v", "libx264", "-crf", "18", "-preset", "veryfast",
                        "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", tmp],
                       check=True, capture_output=True)

    got = _export(out, build, minimum=max(0.1, keep / float(info["fps"] or FPS) * 0.8))
    return {"ok": True, "file": str(out), "seconds": got["seconds"], "trimmed": True, "frames": keep}


def build_program(order_id, out=None, width=None, height=None, logo=None):
    """Готовая программа: сцены по порядку, вставки — монтажными карточками, без дыр и заглушек."""
    order = order_get(order_id)
    if not order:
        raise ValueError("AI TV: заказ не найден: " + str(order_id))
    brand = brand_get(order.get("brand") or "")
    if not brand:
        raise ValueError("AI TV: у заказа нет бренда")
    media, files, missing, cards = scene_media(order), [], [], []
    for scene, path in zip(order.get("scenes", []), media):
        if not scene.get("generated", True):
            got = cta_card(order, brand, text=scene.get("text") or None, seconds=float(scene["seconds"]),
                           logo=logo)
            files.append(got["file"])
            cards.append({"index": scene["index"], "file": got["file"], "seconds": got["seconds"]})
            continue
        if not path or not os.path.isfile(str(path)):
            missing.append(scene["index"])
            continue
        head, tail = int(scene.get("trim_head") or 0), int(scene.get("trim_tail") or 0)
        if head or tail:                      # стыки не повторяют кадры: режем служебное внутри сцены
            cut = os.path.join(_dir("export"), f"{slug(order['id'])}-s{scene['index'] + 1:02d}-trim.mp4")
            got = trim_clip(path, cut, head, tail)
            files.append(got["file"])
            continue
        files.append(str(path))
    if missing:
        raise ValueError("AI TV: у сцен нет готовых файлов: " + ", ".join(str(i + 1) for i in missing))
    if not files:
        raise ValueError("AI TV: в заказе нет готовых сцен")
    out = out or os.path.join(_dir("export"), f"{slug(order['id'])}-program.mp4")
    got = playlist_export(files, out, width=width, height=height)
    return {**got, "cards": cards, "missing": []}


def _prompt_server_port():
    try:
        from server import PromptServer
        return getattr(PromptServer.instance, "port", 8188) or 8188
    except Exception:
        return 8188


def scene_block_reason(scene):
    """Почему сцену нельзя отправлять в GPU: пустой текст или неутверждённый шаблонный черновик.

    Текст от писателя (модели) готов к работе; шаблонный черновик — только заготовка, и человек обязан
    его увидеть и утвердить. Пустая строка не отправляется никогда: H3 сгенерирует что угодно, и это
    оплаченный впустую прогон. Возврат причины, а не bool, чтобы UI показывал, что именно сделать.
    """
    if not scene.get("generated", True):
        return ""
    text = str(scene.get("prompt") or "").strip()
    if not text:
        return "промт пуст — сцену нужно написать (кнопка «Написать промты» или ручная правка)"
    if scene.get("draft") and not scene.get("approved"):
        return "шаблонный черновик не утверждён — проверьте текст и нажмите «Утвердить»"
    return ""


def order_approve(order_id, only=None):
    """Явное утверждение текстов: черновик становится рабочим промтом, правка сбрасывает утверждение."""
    order = order_get(order_id)
    if not order:
        raise ValueError("AI TV: заказ не найден: " + str(order_id))
    pick = None
    if only is not None:
        pick = {int(x) for x in (only if isinstance(only, (list, tuple, set)) else [only])}
    approved = []
    for scene in order.get("scenes", []):
        if pick is not None and int(scene["index"]) not in pick:
            continue
        if not str(scene.get("prompt") or "").strip():
            continue
        if scene.get("approved"):
            continue
        scene["approved"] = True
        scene["blocked"] = ""
        if scene.get("state") in ("blocked", ""):
            scene["state"] = "draft"
        approved.append(int(scene["index"]))
    order_update(order)
    return {"order": order["id"], "approved": approved}


def order_run(order_id, limit=None, only=None, force=False):
    """Идемпотентная очередь: отправляем только то, чего нет, что устарело или что просили заново.

    Повторное «Запустить» не должно плодить дубли в очереди ComfyUI: сцена с готовым файлом нужной длины и
    тем же ключом параметров остаётся готовой, сцена, чьё задание ещё висит в очереди или в истории, не
    отправляется второй раз, а вставка-карточка вообще не генерация.
    """
    import urllib.request, urllib.error
    order = order_get(order_id)
    if not order:
        raise ValueError("AI TV: заказ не найден: " + str(order_id))
    brand = brand_get(order["brand"])
    if not brand:
        raise ValueError("AI TV: у заказа нет бренда")
    r = normalize_render(brand.get("render"))
    if not r["model"] or not r["clip"] or not r["vae"]:
        raise ValueError("AI TV: в бренде не заполнены модель, энкодер и VAE")
    port = _prompt_server_port()
    pick = None
    if only is not None:
        pick = {int(x) for x in (only if isinstance(only, (list, tuple, set)) else [only])}
    media = scene_media(order)
    sent, errors, ready, waiting, cards, blocked_out = [], [], [], [], [], []
    for scene, path in zip(order.get("scenes", []), media):
        idx = int(scene["index"])
        if pick is not None and idx not in pick:
            continue
        if limit and len(sent) + len(ready) >= int(limit):
            break
        if not scene.get("generated", True):             # вставка — монтажный блок, H3 её не генерирует
            scene["state"] = "card"
            cards.append(idx)
            continue
        # Проверка текста стоит до force/готовности: force перегенерирует утверждённую сцену, но не
        # проносит пустой или неутверждённый черновик в GPU.
        blocked = scene_block_reason(scene)
        if blocked:
            scene["state"] = "blocked"
            scene["blocked"] = blocked
            blocked_out.append({"index": idx, "reason": blocked})
            continue
        key = scene_key(order, brand, scene)
        if scene.get("key") != key:
            had_key = bool(scene.get("key"))          # первый запуск ключа не имеет — это не «устарело»
            scene["key"] = key
            # файл под этим id мог быть снят с другими настройками: он не пропадает, но и не «готово»
            scene["stale"] = bool(had_key and path and valid_scene_file(scene, path))
            scene["state"] = "draft"
        if not force and scene.get("prompt_id") and scene.get("state") in ("queued", "running") \
                and still_queued(scene["prompt_id"], port):
            waiting.append(idx)
            continue
        if not force and valid_scene_file(scene, path) and not scene.get("stale"):
            scene["state"] = "ready"
            ready.append(idx)
            continue
        project = _project_for_scene(order, brand, scene)
        graph = {"1": {"class_type": "ZL_H3ZeroStudioLab",
                       "inputs": {"project": json.dumps(project, ensure_ascii=False),
                                  "assembly_mode": "Потоковый (MP4, экономия RAM)"}}}
        body = json.dumps({"prompt": graph, "client_id": "h3_tv_studio"}).encode()
        req = urllib.request.Request(f"http://127.0.0.1:{port}/prompt", data=body,
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=60) as f:
                scene["prompt_id"] = json.loads(f.read())["prompt_id"]
                scene["queued"] = time.time()
                scene["state"] = "queued"
                scene["error"] = ""
                sent.append(idx)
        except (urllib.error.HTTPError, OSError, ValueError) as e:
            scene["state"] = "failed"
            scene["error"] = str(e)[:300]
            errors.append({"index": idx, "error": str(e)[:200]})
    done = len(ready) + len(cards)
    total = len(order.get("scenes", []))
    order["status"] = ("completed" if done >= total else ("running" if sent or waiting else
                                                          order.get("status", "draft")))
    order_update(order)
    return {"order": order["id"], "queued": sent, "ready": ready, "waiting": waiting, "cards": cards,
            "errors": errors, "blocked": blocked_out, "done": done, "total": total}


def status(order):
    media = scene_media(order)
    brand = brand_get(order.get("brand") or "") or {}
    out, ready = [], 0
    for s, m in zip(order.get("scenes", []), media):
        card = not s.get("generated", True)
        ok = bool(m and valid_scene_file(s, m)) if not card else True
        stale = bool(m) and not card and s.get("key") and s.get("key") != scene_key(order, brand, s)
        if ok and not stale:
            ready += 1
        out.append({"index": s["index"], "kind": s["kind"], "seconds": s["seconds"], "card": card,
                    "ready": ok and not stale, "stale": stale, "state": s.get("state") or "draft",
                    "file": m, "error": s.get("error") or "",
                    "source": s.get("source") or "", "draft": bool(s.get("draft")),
                    "approved": bool(s.get("approved")), "blocked": scene_block_reason(s)})
    return {"order": order.get("id"), "scenes": out, "ready": ready, "total": len(media),
            "status": order.get("status") or "draft"}
