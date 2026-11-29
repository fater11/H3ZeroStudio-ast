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
    """ComfyUI отдаёт имена подпапок через «\\», а граф принимает ровно то, что в списке."""
    want = str(wanted).replace("\\", "/")
    for name in names or []:
        if str(name).replace("\\", "/") == want:
            return str(name)
    return None


def available():
    """Что есть на диске и в узлах: без этого апскейл не ставится в очередь вообще."""
    models = _folder("diffusion_models")
    vaes = _folder("vae")
    model_name = _resolve(models, MODEL_NAME)
    vae_name = _resolve(vaes, VAE_NAME)
    have_model = bool(model_name)
    have_vae = bool(vae_name)
    have_node = False
    try:
        from comfy_extras.nodes_wan import RelayVSRConditioning  # noqa: F401  (нужен самому узлу OreX)
        have_node = True
    except Exception:
        pass
    if not have_node:
        try:                                   # узел OreX регистрируется своим паком
            import nodes as _nodes
            have_node = NODE in getattr(_nodes, "NODE_CLASS_MAPPINGS", {})
        except Exception:
            have_node = False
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


def graph(file, prefix="video/H3_relay", output_resolution="Default", input_resolution="Default",
          chunk_frames=180, overlap_frames=15, steps=1, cfg=1.0, sampler="euler", scheduler="simple",
          detail=1.0, encoder="x264_medium", stream_decode=True, continue_if_stopped=True, seed=777):
    """Граф ComfyUI: LoadVideo → RelayVSRAutoChunked (он же пишет MP4 со звуком исходника)."""
    if not file:
        raise ValueError("Апскейл RelayVSR: не выбран видеофайл")
    res = output_resolution if output_resolution in RESOLUTIONS else "Default"
    in_res = input_resolution if input_resolution in RESOLUTIONS else "Default"
    enc = encoder if encoder in ENCODERS else "x264_medium"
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


def queue(video, prefix=None, **params):
    """Ставим апскейл в очередь ComfyUI и возвращаем id: ждать в HTTP-обработчике нельзя."""
    import urllib.request
    ok = available()
    if not ok["ok"]:
        raise RuntimeError("Апскейл RelayVSR недоступен: " + ok["reason"])
    file = stage(video)
    base = (prefix or ("video/" + os.path.splitext(os.path.basename(str(video)))[0] + "_relay")).replace("\\", "/")
    body = json.dumps({"prompt": graph(file, prefix=base, **params), "client_id": "h3lab_relay"}).encode()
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
