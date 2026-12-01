"""Сравнение режимов продления (Extend / Cut / overlap / lock) на серии из N отрезков.

Задача владельца: понять, откуда берётся «пережигание» картинки на длинных цепочках —
из модели (встроенный turbo) или из режима продления. Генерация — pi 4 шага
(piflow_steps=4, final_mode=full) либо 8 шагов на turbo-модели.

Запуск (dry-run по умолчанию):
  python dev/experiments/extend_modes_matrix.py --list
  python dev/experiments/extend_modes_matrix.py --model refgate --gen pi4 --chains lock2,cut --segments 3 --frames 124
  ... --commit        # реальный прогон

Никогда не прерывает активную очередь: ждёт idle, отдельные project id, ничего не перезаписывает.
"""
from __future__ import annotations

import argparse
import json
import os
import struct
import sys
import time
import uuid
from pathlib import Path
from urllib.request import Request, urlopen

API = os.environ.get("H3LAB_API", "http://127.0.0.1:8188")
BASE = Path(os.environ.get("COMFYUI_PATH", r"H:\ComfyUI-Easy-Install\ComfyUI"))
from pathlib import Path as _P0
import os as _o0
REPORT = _P0(_o0.environ.get("COMFYUI_PATH") or r"H:/ComfyUI-Easy-Install/ComfyUI") / "output" / "h3labstudio" / "_exp" / "extend_modes_status.json"
REPORT.parent.mkdir(parents=True, exist_ok=True)
# По умолчанию — нормальный портрет анфас (решение владельца 2026-12-01): лист из 4 ракурсов
# давал слабую личность. Старые прогоны на листе не перезапускаем, они остаются как есть.
REF_IMAGE = os.environ.get("H3LAB_REF", "ref_person2.png")   # лежит в ComfyUI/input

# Три подтверждённых Ref2VA-чекпоинта (плюс варианты, реально лежащие на диске).
MODELS = {
    "refgate": r"video\H3\RefGate_Pruned_INT8_convrot.safetensors",
    "10eros": r"video\H3\10Eros_Max_8stepTurbo_v1.0_ref2va_orthfix_int8.safetensors",
    "hybrid_turbo": r"video\H3\minimax_h3_hybrid_Turbo V3.0_RefGate_Pruned_INT8.safetensors",
    # denomix исключён владельцем 2026-12-01
    "refdelta": r"video\H3\MiniMax-H3-Pruned-Ref-Delta-Fused-r1024-comfy-int8-convrot.safetensors",
    "motiontie": r"video\H3\motiontie_v2Sing_hybrid_turbo_int8_minmaxxed.safetensors",
    # не-турбо кандидаты (по метаданным/имени Turbo нигде не заявлен), все pi4-совместимы
    # cleantie исключён владельцем 2026-12-01
    "handtie": r"video\H3\handtie_v2Sing_hybrid_anatomy_int8_convrot.safetensors",
    "singularity_pruned": r"video\H3\Minimax-h3_Singularity_ref2va_Pruned_v1.3_int8.safetensors",
    "s3_raw": r"video\H3\s3_raw_int8.safetensors",
}

# Режимы продления. extend = продолжение предыдущего отрезка, cut = отдельный кадр.
CHAINS = {
    "lock2": dict(link="extend", overlap_blocks=2, lock_overlap=True,  label="Extend, overlap 2 блока, стык залочен"),
    "free2": dict(link="extend", overlap_blocks=2, lock_overlap=False, label="Extend, overlap 2 блока, стык не залочен"),
    "ov1":   dict(link="extend", overlap_blocks=1, lock_overlap=True,  label="Extend, overlap 1 блок"),
    "cut":   dict(link="cut",    overlap_blocks=0, lock_overlap=True,  label="Cut: каждый отрезок с нуля"),
}

# Режимы генерации.
GENS = {
    "t8lcm": dict(final_mode="full", steps=8, piflow_steps=0, scheduler="simple", sampler="lcm",
                  label="1 этап, 8 шагов, LCM/simple (встроенный turbo)"),
    "pi4":  dict(final_mode="full", steps=4, piflow_steps=4, scheduler="simple", sampler="euler", label="pi 4 шага (DWD)"),
    "t8":   dict(final_mode="full", steps=8, piflow_steps=0, scheduler="simple", sampler="euler", label="8 шагов (встроенный turbo)"),
    "luna": dict(final_mode="luna", steps=8, piflow_steps=0, scheduler="simple", sampler="euler", label="Low Res → High Res 4+4"),
}


_SPARSE: dict = {}


def sparse_accel():
    """Разреженное внимание как в просьбе владельца: VSA 10% или SLA 13%, старт 0.2."""
    return dict(_SPARSE)


def api(path, data=None, timeout=30, attempts=3):
    """Устойчиво к перезапуску ComfyUI: короткие повторы вместо падения."""
    payload = None if data is None else json.dumps(data, ensure_ascii=False).encode("utf-8")
    last = None
    for i in range(attempts):
        try:
            req = Request(API + path, data=payload,
                          headers={"Content-Type": "application/json"} if data is not None else {})
            with urlopen(req, timeout=timeout) as response:
                return json.load(response)
        except Exception as exc:
            last = exc
            time.sleep(10 * (i + 1))
    raise last


def model_header(which):
    """Только заголовок safetensors: размер, число блоков, dtype adaln."""
    file = BASE / "models" / "diffusion_models" / MODELS[which]
    with file.open("rb") as f:
        size = struct.unpack("<Q", f.read(8))[0]
        if not 0 < size < 16_000_000:
            raise ValueError("invalid safetensors header: " + str(file))
        header = json.loads(f.read(size))
    keys = list(header)
    blocks = sorted(int(k.split(".")[1]) for k in keys
                    if k.startswith("blocks.") and k.split(".")[1].isdigit())
    adaln = next((k for k in keys if "adaln_proj" in k and k.endswith("weight")), None)
    return {"path": str(file.relative_to(BASE)), "bytes": file.stat().st_size,
            "blocks": (max(blocks) + 1) if blocks else 0,
            "adaln_shape": (header.get(adaln) or {}).get("shape") if adaln else None,
            "dtype": (header.get(adaln) or {}).get("dtype") if adaln else None}


def prompt_for(seconds: int) -> str:
    sys.path.insert(0, str(Path(__file__).parent))
    from pi_ref2va_matrix import PROMPTS  # type: ignore
    return PROMPTS[10 if seconds <= 12 else 15]


def idle():
    if api("/queue").get("queue_running") or api("/queue").get("queue_pending"):
        return False
    current = (api("/h3lab/runs").get("data") or {}).get("current") or {}
    return current.get("status") != "running"


def _overrides():
    """Дополнительные настройки поверх кейса: --set level_lock=false,video_ramp_frames=4"""
    out = {}
    for part in (OVERRIDES.get("raw") or "").split(","):
        if "=" not in part:
            continue
        k, v = part.split("=", 1)
        v = v.strip()
        if v.lower() in ("true", "false"):
            out[k.strip()] = v.lower() == "true"
        else:
            try:
                out[k.strip()] = int(v)
            except ValueError:
                try:
                    out[k.strip()] = float(v)
                except ValueError:
                    out[k.strip()] = v
    return out


OVERRIDES: dict = {}


def build(which, gen, chain, segments, frames, mp):
    g, c = GENS[gen], CHAINS[chain]
    name = MODELS[which]
    project_id = f"ext_{chain}_{gen}_{which}_{segments}x{frames}_{uuid.uuid4().hex[:9]}"
    settings = {
        "res_mode": "mp", "megapixels": mp, "aspect": "16:9",
        "quality": "final", "final_mode": g["final_mode"], "denoise": 1.0,
        "steps": g["steps"], "piflow_steps": g["piflow_steps"], "piflow_lora4": "", "piflow_lora2": "",
        "cfg": 1, "sampler": g.get("sampler", "euler"), "scheduler": g["scheduler"],
        "shift_video": 12, "shift_audio": 3, "seed": 424242,
        "cache": True, "preview_suppress": True,
        "lowhigh_low_steps": 4, "lowhigh_scale": 0.60, "lowhigh_denoise": 0.65, "high_mode": "split",
        "model_preset": "main",
        "overlap_blocks": c["overlap_blocks"], "lock_overlap": c["lock_overlap"],
        "continuation_method": "extend" if c["link"] == "extend" else "cut",
        "continuity_ref": False, "audio_seam_lock": True, "audio_context_sec": 1,
        "unload_text_encoder": False,
        "accel": {"attention": "kitchen", "veda": False, "teacache": False, "compile": False,
                  **sparse_accel()},
    }
    settings.update(_overrides())          # --set level_lock=false,video_ramp_frames=4 ...
    preset = {"name": f"{which} {gen} {chain}", "base": "unet", "model": name, "dtype": "default",
              "clip": "Minimaxh3QPFixed_comfyQuants_int8.safetensors",
              "vae": "minimax_h3_video_vae_fp16.safetensors",
              "audio_vae": "minimax_h3_audio_vae_fp32.safetensors", "loras": []}
    prompt = prompt_for(frames / 24)
    segs = []
    for i in range(segments):
        seg = {"id": f"seg{i + 1:02d}", "link": ("cut" if i == 0 else c["link"]), "frames": frames,
               "prompt": prompt, "refs": ["refperson"], "overlap_blocks": c["overlap_blocks"]}
        segs.append(seg)
    project = {
        "id": project_id, "name": f"EXT {chain}/{gen} {which} {segments}x{frames}",
        "run": {"only": -1, "upto": -1, "kind": "full", "operation": "generate"},
        "settings": settings, "model_presets": {"main": preset},   # settings уже с учётом --set
        "assets": [{"id": "refperson", "name": "Reference person", "file": REF_IMAGE,
                    "type": "input", "subfolder": "", "category": "character"}],
        "segments": segs,
    }
    return {"prompt": {"88": {"class_type": "ZL_H3ZeroStudioLab",
                              "inputs": {"project": json.dumps(project, ensure_ascii=False)}}},
            "client_id": "h3lab-extend-matrix-" + uuid.uuid4().hex}, project_id, project


def save(rows):
    draft = REPORT.with_suffix(".json.tmp")
    draft.write_text(json.dumps(rows, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(draft, REPORT)


def wait_done(prompt_id, timeout_s=7200):
    started = time.time()
    while time.time() - started < timeout_s:
        hist = api(f"/history/{prompt_id}")
        entry = hist.get(prompt_id) if isinstance(hist, dict) else None
        if entry:
            status = (entry.get("status") or {})
            if status.get("completed") or status.get("status_str") in ("success", "error"):
                return entry
        time.sleep(10)
    raise TimeoutError("prompt " + prompt_id)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="refgate", choices=sorted(MODELS))
    ap.add_argument("--gen", default="pi4", choices=sorted(GENS))
    ap.add_argument("--chains", default="lock2")
    ap.add_argument("--segments", type=int, default=3)
    ap.add_argument("--frames", type=int, default=124)
    ap.add_argument("--mp", type=float, default=1.0)
    ap.add_argument("--sparse", default="", help="разреженное внимание: 'vsa:10:0.2' или 'sla:13:0.2'")
    ap.add_argument("--set", default="", help="переопределить настройки: level_lock=false,video_ramp_frames=4")
    ap.add_argument("--commit", action="store_true", help="реально отправить в очередь")
    ap.add_argument("--list", action="store_true")
    args = ap.parse_args()

    if args.list:
        for k, v in CHAINS.items():
            print(f"{k:6} {v['label']}  (overlap_blocks={v['overlap_blocks']}, lock={v['lock_overlap']})")
        print("-" * 60)
        for k, v in GENS.items():
            print(f"{k:6} {v['label']}  (steps={v['steps']}, piflow={v['piflow_steps']}, final_mode={v['final_mode']})")
        print("-" * 60)
        for k in MODELS:
            try:
                h = model_header(k)
                print(f"{k:13} {h['path']}  blocks={h['blocks']}  adaln={h['dtype']}  {h['bytes'] / 2**30:.2f} GB")
            except Exception as e:
                print(f"{k:13} НЕТ ФАЙЛА: {e}")
        return

    if args.sparse:
        method, keep, start = (args.sparse.split(":") + ["10", "0.2"])[:3]
        _SPARSE.update({"sparse": True, "sparse_method": method.lower(), "sparse_keep": int(keep),
                        "sparse_start": float(start)})
    OVERRIDES["raw"] = args.set or ""
    rows = json.loads(REPORT.read_text(encoding="utf-8")) if REPORT.exists() else []
    print("MODEL", args.model, "| GEN", args.gen, "| segments", args.segments, "| frames", args.frames,
          "| MP", args.mp, "| commit", args.commit, flush=True)
    for chain in [c.strip() for c in args.chains.split(",") if c.strip()]:
        payload, project_id, project = build(args.model, args.gen, chain, args.segments, args.frames, args.mp)
        row = {"t": time.strftime("%Y-%m-%d %H:%M:%S"), "chain": chain, "gen": args.gen, "model": args.model,
               "segments": args.segments, "frames": args.frames, "mp": args.mp,
               "settings": {k: project["settings"][k] for k in
                            ("final_mode", "steps", "piflow_steps", "high_mode", "overlap_blocks",
                             "lock_overlap", "scheduler", "seed", "megapixels")},
               "links": [s["link"] for s in project["segments"]], "status": "dry"}
        if not args.commit:
            rows.append(row)
            print("DRY", chain, json.dumps(row["settings"], ensure_ascii=False), row["links"], flush=True)
            continue
        while not idle():
            time.sleep(15)
        started = time.time()
        row["prompt_id"] = api("/prompt", payload)["prompt_id"]
        row["status"] = "queued"
        print("QUEUED", chain, row["prompt_id"], flush=True)
        rows.append(row)
        save(rows)
        try:
            entry = wait_done(row["prompt_id"])
            msgs = ((entry.get("status") or {}).get("messages") or [])
            failed = [m for m in msgs if m[0] == "execution_error"]
            row["status"] = "error" if failed else "success"
            row["runtime_s"] = round(time.time() - started, 2)
            row["error"] = json.dumps(failed, ensure_ascii=False)[:600] if failed else None
        except Exception as exc:
            row["status"] = "timeout"
            row["runtime_s"] = round(time.time() - started, 2)
            row["error"] = str(exc)[:300]
        print("DONE", chain, row["status"], row.get("runtime_s"), flush=True)
        save(rows)
    print("MATRIX_DONE", REPORT, flush=True)


if __name__ == "__main__":
    main()
