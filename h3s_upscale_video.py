"""Финальный апскейл готового видео через RelayVSR x2 (OreX Auto Chunked) — без повторной генерации.

RelayVSR — одношаговая (lightx2v) дистиллированная видео-апскейл-модель: x2, сохраняет движение между
кадрами (в отличие от покадровых GAN-апскейлеров), а узел OreX сам режет ролик на чанки и склеивает его
с исходным звуком. Здесь только сборка графа и постановка в ComfyUI: своего апскейлера пак не заводит.
"""
import json
import os
import shutil
import time

MODEL_NAME = "RelayVSR/relayvsr_x2_lightx2v_int8_convrot.safetensors"
VAE_NAME = "relayvsr_flash_vae_x2_fp32.safetensors"
NODE = "RelayVSRAutoChunked"

# KandinskySR (пак ComfyUI-KandinskySR) — тестовый движок: свои ноды, x2/x2.25/x4, окна по кадрам
K_DIT = "kandinsky-sr/kandinsky6_vsr_2.0_distilled2steps_int8_convrot.safetensors"
K_KVAE = "kandinsky-sr/kandinsky_kvae_3d_2.0_t4s16_bf16.safetensors"
K_X2 = "kandinsky-sr/kandinsky6_sr_latent_upscaler_x2_bf16.safetensors"
K_X4 = "kandinsky-sr/kandinsky6_sr_latent_upscaler_x4_bf16.safetensors"
K_LOADER = "KandinskyVideoSRLoader"
K_NODE = "KandinskyVideoSRUpscale"
K_SCALES = ("2x", "2.25x", "4x")
ENGINES = ("relay", "kandinsky")
CHUNK_STEP = 15                    # узел требует кадры чанка/перекрытия кратными 15
CHUNK_RANGE = (15, 4095)
OVERLAP_RANGE = (0, 240)
RESOLUTIONS = ("Default", "720p", "1080p", "2k", "4k")
ENCODERS = ("x264_medium", "x264_veryfast", "nvenc")


def _folder(name):
    try:
        import folder_paths
        return folder_paths.get_filename_list(name)
    except Exception:
        return []


def _resolve(names, wanted):
    """Имя модели в графе должно совпасть с тем, что отдаёт ComfyUI: папка может быть подпапкой.

    Загрузчик кладёт файл в корень models/diffusion_models, а вручную люди — в подпапку RelayVSR:
    поэтому сверяем и полный путь, и один базовый файл.
    """
    want = str(wanted).replace("\\", "/")
    base = want.split("/")[-1].lower()
    exact = [str(n) for n in (names or []) if str(n).replace("\\", "/") == want]
    if exact:
        return exact[0]
    loose = [str(n) for n in (names or []) if os.path.basename(str(n).replace("\\", "/")).lower() == base]
    return loose[0] if len(loose) == 1 else None


def k_available():
    """KandinskySR тестом: ноды пака и все четыре файла модели (иначе ComfyUI отвергнет граф)."""
    def _have(folder, wanted):
        return bool(_resolve(_folder(folder), wanted))
    parts = {"node": _nodes_present(K_NODE, K_LOADER),
             "dit": _have("diffusion_models", K_DIT), "kvae": _have("vae", K_KVAE),
             "x2": _have("latent_upscale_models", K_X2), "x4": _have("latent_upscale_models", K_X4)}
    missing = [name for name, ok in (("узел KandinskySR (пак ComfyUI-KandinskySR)", parts["node"]),
                                     ("DiT kandinsky6_vsr_2.0", parts["dit"]),
                                     ("KVAE kandinsky_kvae_3d_2.0", parts["kvae"]),
                                     ("latent upscaler x2", parts["x2"]),
                                     ("latent upscaler x4", parts["x4"])) if not ok]
    reason = ("нет: " + ", ".join(missing)) if missing else ""
    return {"ok": not reason, "engine": "kandinsky", "reason": reason, **parts}


_NODE_CACHE: dict[str, tuple[float, bool]] = {}


def _node_known(node_id):
    """Есть ли нода в запущенном ComfyUI: спрашиваем только её (/object_info/<id>), кеш 30 с.

    Полный /object_info на большой установке отвечает слишком долго, а по одной ноде — миллисекунды.
    """
    now = time.time()
    hit = _NODE_CACHE.get(node_id)
    if hit and now - hit[0] < 30:
        return hit[1]
    try:
        import urllib.request
        with urllib.request.urlopen(f"http://127.0.0.1:{_port()}/object_info/{node_id}", timeout=20) as f:
            body = json.loads(f.read() or b"{}")
        found = node_id in body
    except Exception:
        found = False
    if found:
        _NODE_CACHE[node_id] = (now, True)          # отсутствие не кешируем: сервер мог ещё грузиться
    return found


def _nodes_present(*ids):
    """Зарегистрированы ли ноды в ComfyUI: без них граф не пройдёт проверку очереди."""
    if all(_node_known(i) for i in ids):
        return True
    try:                                    # сервер недоступен — смотрим локальный реестр модуля
        import nodes as _nodes
        have = getattr(_nodes, "NODE_CLASS_MAPPINGS", {})
        return bool(have) and all(i in have for i in ids)
    except Exception:
        return False


def available(engine="relay"):
    """Что есть на диске и в узлах: без этого апскейл не ставится в очередь вообще."""
    if engine == "kandinsky":
        return k_available()
    models = _folder("diffusion_models")
    vaes = _folder("vae")
    model_name = _resolve(models, MODEL_NAME)
    vae_name = _resolve(vaes, VAE_NAME)
    have_model = bool(model_name)
    have_vae = bool(vae_name)
    have_node = _nodes_present(NODE)
    reason = ""
    if not have_node:
        reason = "нет узла RelayVSR Auto Chunked (OreX) — обновите ComfyUI и пак OreX"
    elif not have_model:
        reason = "нет модели RelayVSR x2 в models/diffusion_models/RelayVSR"
    elif not have_vae:
        reason = "нет Flash VAE relayvsr_flash_vae_x2_fp32 в models/vae"
    return {"ok": not reason, "node": have_node, "model": have_model, "vae": have_vae,
            "reason": reason, "model_name": model_name or MODEL_NAME, "vae_name": vae_name or VAE_NAME}


def _snap(value, low, high, step=CHUNK_STEP):
    """Чанк и перекрытие у узла обязаны быть кратны 15: округляем к ближайшему кратному в допуске."""
    v = int(round(float(value) / step) * step)
    return max(low, min(high, v))


def _kandinsky_graph(file, prefix="video/kandinsky_sr", scale="2x", kernels="fast", window_frames=361,
                     stitch="pixels", seed=42, overlap=0.2, encoder="auto"):
    """Граф тестового апскейла KandinskySR: LoadVideo → Kandinsky-загрузчик → апскейл → SaveVideo.

    Окно по умолчанию 361 кадр (15 с): длиннее ролик режется на перекрывающиеся окна, память не растёт.
    """
    names = k_available()
    if not names["ok"]:
        raise RuntimeError("Апскейл KandinskySR недоступен: " + names["reason"])
    if scale not in K_SCALES:
        raise ValueError("KandinskySR: масштаб из " + ", ".join(K_SCALES))
    # узел принимает окна 17 + 8k (17..505)
    window = int(window_frames)
    window = 17 + 8 * int(round((window - 17) / 8.0))
    window = max(17, min(505, window))
    return {
        "1": {"class_type": "LoadVideo", "inputs": {"file": str(file)}},
        "2": {"class_type": K_LOADER, "inputs": {
            "dit": _resolve(_folder("diffusion_models"), K_DIT),
            "kvae": _resolve(_folder("vae"), K_KVAE),
            "upscaler_x2": _resolve(_folder("latent_upscale_models"), K_X2),
            "upscaler_x4": _resolve(_folder("latent_upscale_models"), K_X4),
            "second_gpu": "none",
        }},
        "3": {"class_type": K_NODE, "inputs": {
            "models": ["2", 0], "video": ["1", 0], "scale": scale, "seed": int(seed),
            "overlap": max(0.0, min(0.9, float(overlap))),
            "encoder": encoder if encoder != "magic" else "auto",
            "kernels": "exact" if kernels == "exact" else "fast",
            "window_frames": window, "stitch": "latent" if stitch == "latent" else "pixels",
        }},
        "4": {"class_type": "SaveVideo", "inputs": {
            "video": ["3", 0], "filename_prefix": str(prefix or "video/kandinsky_sr"), "format": "mp4"}},
    }


def graph(file=None, prefix=None, engine="relay", **params):
    """Один вход для обоих движков: лишние параметры другого движка молча отбрасываются."""
    if engine == "kandinsky":
        keep = ("scale", "kernels", "window_frames", "stitch", "seed", "overlap", "encoder")
        return _kandinsky_graph(file, prefix=prefix or "video/kandinsky_sr",
                                **{k: params[k] for k in keep if k in params})
    keep = ("output_resolution", "input_resolution", "chunk_frames", "overlap_frames", "steps", "cfg",
            "sampler", "scheduler", "detail", "encoder", "stream_decode", "continue_if_stopped", "seed")
    return _relay_graph(file, prefix=prefix or "video/H3_relay", **{k: params[k] for k in keep if k in params})


def _relay_graph(file, prefix="video/H3_relay", output_resolution="Default", input_resolution="Default",
          chunk_frames=180, overlap_frames=15, steps=1, cfg=1.0, sampler="euler", scheduler="simple",
          detail=1.0, encoder="x264_medium", stream_decode=True, continue_if_stopped=True, seed=777):
    """Граф ComfyUI: LoadVideo → RelayVSRAutoChunked (он же пишет MP4 со звуком исходника)."""
    if not file:
        raise ValueError("Апскейл RelayVSR: не выбран видеофайл")
    res = output_resolution if output_resolution in RESOLUTIONS else "Default"
    in_res = input_resolution if input_resolution in RESOLUTIONS else "Default"
    enc = encoder if encoder in ENCODERS else "x264_medium"
    chunk_frames = _snap(chunk_frames, *CHUNK_RANGE)
    overlap_frames = min(_snap(overlap_frames, *OVERLAP_RANGE), chunk_frames-CHUNK_STEP)
    names = available()                              # имена берём из списка ComfyUI: подпапка с «\\»
    return {
        "1": {"class_type": "LoadVideo", "inputs": {"file": str(file)}},
        "2": {"class_type": "UNETLoader", "inputs": {"unet_name": names["model_name"], "weight_dtype": "default"}},
        "3": {"class_type": "VAELoader", "inputs": {"vae_name": names["vae_name"]}},
        "4": {"class_type": NODE, "inputs": {
            "video": ["1", 0], "model": ["2", 0], "vae": ["3", 0],
            "chunk_frames": _snap(chunk_frames, *CHUNK_RANGE),
            "overlap_frames": _snap(overlap_frames, *OVERLAP_RANGE, step=CHUNK_STEP),
            "continue_if_stopped": bool(continue_if_stopped),
            "seed": int(seed),
            "filename_prefix": str(prefix or "video/H3_relay"),
            "video_encoder": enc,
            "stream_flash_decode": bool(stream_decode),
            "input_resolution": in_res,
            "output_resolution": res,
            "steps": max(1, int(steps)),
            "cfg": float(cfg),
            "sampler_name": str(sampler or "euler"),
            "scheduler": str(scheduler or "simple"),
            "detail": max(0.0, min(1.0, float(detail))),
        }},
    }


def _port():
    try:
        from server import PromptServer
        return int(getattr(PromptServer.instance, "port", 8188) or 8188)
    except Exception:
        return 8188


def _input_dir():
    try:
        import folder_paths
        return os.path.abspath(folder_paths.get_input_directory())
    except Exception:
        return os.path.abspath(os.path.join(os.getcwd(), "input"))


def stage(video):
    """Кладём ролик во входы ComfyUI под стабильным именем: LoadVideo видит только input/."""
    src = os.path.abspath(str(video))
    if not os.path.isfile(src):
        raise FileNotFoundError("Апскейл RelayVSR: файл не найден: " + str(video))
    inp = _input_dir()
    if os.path.dirname(src).lower() == inp.lower():
        return os.path.basename(src)
    name = f"h3_relay_{int(time.time())}_{os.path.basename(src)}"
    os.makedirs(inp, exist_ok=True)
    shutil.copyfile(src, os.path.join(inp, name))
    return name



# ---------------------------------------------------------------- зависимости (что ставить пользователю)
NODE_DEPS = {
    "relay": [
        {"name": "RelayVSR Auto Chunked (пак comfyui-OreX)", "kind": "pack",
         "url": "https://github.com/orex2121/comfyui-OreX",
         "install": "git clone https://github.com/orex2121/comfyui-OreX custom_nodes/comfyui-OreX",
         "nodes": (NODE,)},
        {"name": "Ядро ComfyUI: LoadVideo, SaveVideo, RelayVSR conditioning/decode", "kind": "builtin",
         "url": "", "install": "обновите ComfyUI до версии с comfy_extras/nodes_wan.py и nodes_video.py",
         "nodes": ("LoadVideo", "SaveVideo", "RelayVSRConditioning", "VSRDecode")},
    ],
    "kandinsky": [
        {"name": "ComfyUI-KandinskySR (Kandinsky 6.0 Video SR 2.0)", "kind": "pack",
         "url": "https://github.com/PedroMarinhoDev/ComfyUI-KandinskySR",
         "install": "git clone https://github.com/PedroMarinhoDev/ComfyUI-KandinskySR custom_nodes/KandinskySR",
         "nodes": (K_LOADER, K_NODE)},
        {"name": "Ядро ComfyUI: LoadVideo, SaveVideo", "kind": "builtin", "url": "",
         "install": "обновите ComfyUI (comfy_extras/nodes_video.py)", "nodes": ("LoadVideo", "SaveVideo")},
    ],
}
MODEL_DEPS = {"relay": ("relay_x2", "relay_vae_x2"),
              "kandinsky": ("kandinsky_dit_int8", "kandinsky_kvae", "kandinsky_lat_x2", "kandinsky_lat_x4")}


def dependencies():
    """Полный список того, что нужно поставить для каждого движка: и ноды, и файлы моделей."""
    from . import h3s_models_dl as md
    out = []
    for engine, rows in NODE_DEPS.items():
        nodes = []
        for row in rows:
            ok = _nodes_present(*row["nodes"])
            nodes.append({**{k: v for k, v in row.items() if k != "nodes"}, "ok": ok,
                          "nodes": list(row["nodes"])})
        models = []
        for mid in MODEL_DEPS[engine]:
            m = md.by_id(mid) or {}
            installed = md.find_installed(m.get("folder") or "", m.get("filename") or "") if m else None
            models.append({"id": mid, "label": m.get("label") or mid, "folder": m.get("folder") or "",
                           "filename": m.get("filename") or "", "size": m.get("size_label") or "",
                           "optional": bool(m.get("optional")), "ok": bool(installed)})
        missing = [n["name"] for n in nodes if not n["ok"]] + [f'{m["label"]} ({m["size"]})' for m in models if not m["ok"]]
        out.append({"engine": engine, "ok": not missing, "nodes": nodes, "models": models, "missing": missing})
    return {"ok": all(e["ok"] for e in out), "engines": out}

def queue(video, prefix=None, engine="relay", **params):
    """Ставим апскейл в очередь ComfyUI и возвращаем id: ждать в HTTP-обработчике нельзя."""
    import urllib.request
    ok = available(engine)
    if not ok["ok"]:
        name = "RelayVSR" if engine == "relay" else "KandinskySR"
        raise RuntimeError(f"Апскейл {name} недоступен: " + ok["reason"])
    file = stage(video)
    tail = "_relay2x" if engine == "relay" else "_kandinsky2x"
    base = (prefix or ("video/" + os.path.splitext(os.path.basename(str(video)))[0] + tail)).replace("\\", "/")
    body = json.dumps({"prompt": graph(file, prefix=base, engine=engine, **params),
                       "client_id": "h3lab_" + engine}).encode()
    req = urllib.request.Request(f"http://127.0.0.1:{_port()}/prompt", data=body,
                                 headers={"Content-Type": "application/json"})
    import urllib.error
    try:
        with urllib.request.urlopen(req, timeout=60) as f:
            pid = json.loads(f.read())["prompt_id"]
    except urllib.error.HTTPError as e:                  # сервер объясняет, какой вход не сошёлся
        detail = e.read().decode("utf-8", "replace")[:600]
        raise RuntimeError(f"Апскейл RelayVSR: ComfyUI отклонил граф ({e.code}): {detail}") from None
    return {"ok": True, "prompt_id": pid, "file": file, "prefix": base}


def state(prompt_id):
    """Состояние задания: очередь/история ComfyUI. Возвращает готовые файлы, если апскейл закончен."""
    import urllib.request
    port = _port()
    with urllib.request.urlopen(f"http://127.0.0.1:{port}/history/{prompt_id}", timeout=10) as f:
        hist = json.loads(f.read() or b"{}")
    entry = hist.get(prompt_id)
    if not entry:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/queue", timeout=10) as f:
            q = json.loads(f.read() or b"{}")
        waiting = any(str(x[1]) == str(prompt_id) for x in (q.get("queue_pending") or []) if len(x) > 1)
        running = any(str(x[1]) == str(prompt_id) for x in (q.get("queue_running") or []) if len(x) > 1)
        return {"status": "running" if (waiting or running) else "unknown", "files": []}
    status = (entry.get("status") or {})
    files = []
    for node in (entry.get("outputs") or {}).values():
        for group in ("images", "videos", "gifs"):
            for item in node.get(group) or []:
                if isinstance(item, dict):
                    files.append(item)
    done = bool(status.get("completed")) or bool(status.get("status_str") == "success")
    if status.get("status_str") == "error" or status.get("status_str") == "failed":
        return {"status": "error", "files": files,
                "error": json.dumps((status.get("messages") or [])[-1:])[:400]}
    return {"status": "done" if (done and files) else ("done" if done else "running"), "files": files}
