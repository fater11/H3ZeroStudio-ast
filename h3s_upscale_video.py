"""Final video super-resolution using H3Lab-owned RelayVSR and KandinskySR nodes.
Only ComfyUI core, Python libraries and model files are required.
"""
import json
import os
import shutil
import time

MODEL_NAME = "RelayVSR/relayvsr_x2_lightx2v_int8_convrot.safetensors"
VAE_NAME = "relayvsr_flash_vae_x2_fp32.safetensors"
NODE = "ZL_H3RelayChunked"

# KandinskySR (встроенный движок) — тестовый движок: свои ноды, x2/x2.25/x4, окна по кадрам
K_DIT = "kandinsky-sr/kandinsky6_vsr_2.0_distilled2steps_int8_convrot.safetensors"
K_KVAE = "kandinsky-sr/kandinsky_kvae_3d_2.0_t4s16_bf16.safetensors"
K_X2 = "kandinsky-sr/kandinsky6_sr_latent_upscaler_x2_bf16.safetensors"
K_X4 = "kandinsky-sr/kandinsky6_sr_latent_upscaler_x4_bf16.safetensors"
K_LOADER = "ZL_H3KandinskyVideoSRLoader"
K_NODE = "ZL_H3KandinskyVideoSRUpscale"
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
    parts = {"node": _nodes_present(K_NODE, K_LOADER, "LoadVideo", "SaveVideo"),
             "dit": _have("diffusion_models", K_DIT), "kvae": _have("vae", K_KVAE),
             "x2": _have("latent_upscale_models", K_X2), "x4": _have("latent_upscale_models", K_X4)}
    missing = [name for name, ok in (("встроенный узел KandinskySR (H3ZeroStudio-Lab)", parts["node"]),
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
    """Use the local registry first; never make a blocking HTTP request to our own server."""
    try:
        import nodes as _nodes
        have = getattr(_nodes, "NODE_CLASS_MAPPINGS", None)
        if have is not None:
            return all(i in have for i in ids)
    except ImportError:
        pass
    return all(_node_known(i) for i in ids)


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
    have_node = _nodes_present(NODE, "LoadVideo", "UNETLoader", "VAELoader", "RelayVSRConditioning", "VSRDecode")
    reason = ""
    if not have_node:
        reason = "нет встроенного RelayVSR H3Lab — обновите H3ZeroStudio-Lab и ComfyUI"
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
        {"name": "RelayVSR Auto Chunked (H3ZeroStudio-Lab)", "kind": "builtin",
         "url": "",
         "install": "обновите H3ZeroStudio-Lab",
         "nodes": (NODE,)},
        {"name": "Ядро ComfyUI: LoadVideo, SaveVideo, RelayVSR conditioning/decode", "kind": "builtin",
         "url": "", "install": "обновите ComfyUI до версии с comfy_extras/nodes_wan.py и nodes_video.py",
         "nodes": ("LoadVideo", "UNETLoader", "VAELoader", "RelayVSRConditioning", "VSRDecode")},
    ],
    "kandinsky": [
        {"name": "Kandinsky 6.0 Video SR 2.0 (H3ZeroStudio-Lab)", "kind": "builtin",
         "url": "",
         "install": "обновите H3ZeroStudio-Lab",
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
        return {"status": "running" if running else "queued" if waiting else "unknown", "files": []}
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


# Project final upscale is intentionally independent of the H3 latent pipeline.
FINAL_NODE = "ZL_H3RelayFinalOutput"

def _project_final_source(pid, ref):
    from pathlib import Path
    from . import h3s_library as lib
    import folder_paths
    if not isinstance(pid,str) or lib.clean_id(pid)!=pid:
        raise ValueError("Invalid project ID")
    root=Path(lib.project_root(pid)).resolve()
    if not isinstance(ref,dict) or ref.get("type")!="output":
        raise ValueError("Select an assembled project MP4")
    out=Path(folder_paths.get_output_directory()).resolve()
    filename=ref.get("filename")
    if not isinstance(filename,str) or Path(filename).name!=filename or not filename.lower().endswith(".mp4"):
        raise ValueError("Invalid MP4 reference")
    path=(out/str(ref.get("subfolder") or "")/filename).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise ValueError("The source video is missing or is not in this project")
    # Only a final from this project's gallery may be upscaled. Never take a
    # raw segment or another project's file from a stale UI selection.
    entry=next((e for e in lib.gallery_list(pid) if e.get("kind")=="final" and e.get("video")==ref),None)
    if entry is None:
        raise ValueError("Assemble the final video first and select it in Gallery")
    return path,entry


def _video_meta(path):
    import av
    with av.open(str(path)) as c:
        v=c.streams.video[0]
        fps=v.average_rate
        frames=int(v.frames or 0)
        if not frames:
            frames=sum(1 for _ in c.decode(v))
        if not frames or not fps:
            raise ValueError("Cannot verify source video frame count or frame rate")
        return {"frames":frames,"fps":fps,"wh":[v.width,v.height],"audio":bool(c.streams.audio)}


def project_final_graph(file,pid,ref,job,**params):
    from . import h3s_library as lib
    import re
    if lib.clean_id(pid)!=pid or not re.fullmatch(r"[a-f0-9]{32}",job):
        raise ValueError("Invalid project upscale job")
    g=graph(file,prefix=f"h3labstudio/{pid}/relay_work/{job}",engine="relay",**params)
    g["5"]={"class_type":FINAL_NODE,"inputs":{"video":["4",0],"source_video":["1",0],
              "project_id":pid,"source_ref":json.dumps(ref,ensure_ascii=False),"job":job}}
    return g


def queue_project_final(pid,ref,**params):
    import uuid,urllib.request,urllib.error
    src,_=_project_final_source(pid,ref)
    ok=available()
    if not ok["ok"]:raise RuntimeError(ok["reason"])
    if not _nodes_present(FINAL_NODE):
        raise RuntimeError("Restart ComfyUI to enable the project RelayVSR output node")
    # No extra GPU job or silent retries. Existing ComfyUI queue serializes this
    # with all other generation jobs. Unique staging name avoids concurrent
    # source collisions, including identical filenames in different projects.
    job=uuid.uuid4().hex
    name="h3_relay_final_"+job+".mp4"
    dest=os.path.join(_input_dir(),name)
    os.makedirs(_input_dir(),exist_ok=True)
    shutil.copyfile(src,dest)
    body={"prompt":project_final_graph(name,pid,ref,job,**params),"client_id":"h3lab_relay_final"}
    req=urllib.request.Request(f"http://127.0.0.1:{_port()}/prompt",data=json.dumps(body).encode(),
                              headers={"Content-Type":"application/json"})
    try:
        with urllib.request.urlopen(req,timeout=60) as f:
            result=json.load(f)
    except urllib.error.HTTPError as e:
        os.unlink(dest)
        raise RuntimeError("RelayVSR: "+e.read().decode("utf8","replace")[:800]) from None
    if not result.get("prompt_id"):
        raise RuntimeError("RelayVSR: ComfyUI did not confirm the job")
    return {"prompt_id":result["prompt_id"],"job":job}


def finalize_project_video(video,source_video,project_id,source_ref,job):
    from pathlib import Path
    from . import h3s_library as lib
    import re,subprocess
    if not re.fullmatch(r"[a-f0-9]{32}",job):
        raise ValueError("Invalid RelayVSR job")
    ref=json.loads(source_ref)
    source,entry=_project_final_source(project_id,ref)
    root=Path(lib.project_root(project_id)).resolve()
    # Read the actual staged source that was submitted, not a possibly edited
    # original project. The local Relay node returns a file-backed VIDEO object.
    staged=Path(source_video.get_stream_source()).resolve()
    if staged.parent!=Path(_input_dir()).resolve() or staged.name!="h3_relay_final_"+job+".mp4":
        raise ValueError("Invalid staged source for RelayVSR")
    raw=Path(video.get_stream_source()).resolve()
    if not raw.is_relative_to(root/"relay_work") or not raw.is_file():
        raise ValueError("RelayVSR did not return the expected output file")
    original=_video_meta(staged);up=_video_meta(raw)
    if up["frames"]!=original["frames"] or up["fps"]!=original["fps"]:
        raise RuntimeError(f"RelayVSR output timeline mismatch: {up['frames']} vs {original['frames']} frames, {up['fps']} vs {original['fps']} fps")
    if up["wh"][0]*up["wh"][1]<=original["wh"][0]*original["wh"][1]:
        raise RuntimeError("Selected output resolution does not enlarge the source")
    ffmpeg=shutil.which("ffmpeg")
    if not ffmpeg:
        import imageio_ffmpeg
        ffmpeg=imageio_ffmpeg.get_ffmpeg_exe()
    final=root/f"relay_{job}.mp4"
    tmp=root/f"relay_{job}.part.mp4"
    # Remux the original audio bitstream, not the intermediate re-encoded AAC.
    # No -shortest: the exact video frame count is authoritative.
    try:
        subprocess.run([ffmpeg,"-nostdin","-v","error","-y","-i",str(raw),"-i",str(staged),
                        "-map","0:v:0","-map","1:a:0?","-c","copy","-movflags","+faststart",str(tmp)],check=True)
        meta=_video_meta(tmp)
        if meta["frames"]!=original["frames"] or meta["fps"]!=original["fps"] or meta["audio"]!=original["audio"]:
            raise RuntimeError("RelayVSR final MP4 validation failed")
        os.replace(tmp,final)
    finally:
        if tmp.exists():tmp.unlink()
    outref={"filename":final.name,"subfolder":f"h3labstudio/{project_id}","type":"output"}
    lib.gallery_add(str(root),{"id":"relay_"+job,"pid":project_id,"project":entry.get("project") or project_id,
        "kind":"upscale","key":"relay_"+job,"video":outref,"frames":meta["frames"],"wh":meta["wh"],
        "relay":True,"source":ref,"prompt":"RelayVSR x2 — final video; original audio stream copied."})
    # Delete only the staging copy and this job's intermediate video after
    # successful publication; source, project and generation caches are intact.
    for path in (staged,raw):
        try:path.unlink()
        except OSError:pass
    return outref


class ZL_H3RelayFinalOutput:
    @classmethod
    def INPUT_TYPES(cls):
        return {"required":{"video":("VIDEO",),"source_video":("VIDEO",),"project_id":("STRING",),
                            "source_ref":("STRING",),"job":("STRING",)}}
    RETURN_TYPES=()
    FUNCTION="run"
    OUTPUT_NODE=True
    CATEGORY="MiniMax H3/H3ZeroStudio Lab"
    def run(self,video,source_video,project_id,source_ref,job):
        ref=finalize_project_video(video,source_video,project_id,source_ref,job)
        return {"ui":{"videos":[ref]}}
