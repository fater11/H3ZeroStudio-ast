"""Пережигание: короткий диагностический Cut-пилот перед длинными pi4-цепочками.

Задание владельца (HANDOFF, раздел «pi4 and Turbo: isolate possible double-distillation overexposure»):
один Cut-отрезок 124 кадра на одинаковых seed/ref/prompt/разрешении/CFG/shift, dense attention,
все опциональные ускорители выключены, без цветокоррекции и без AV-кэша; сырые float-статистики
переэкспозиции (`h3s_gen._clip_stats` → output/h3labstudio/_clip_stats.jsonl) вместе с MP4.

Кейсы:
  A  clean-база (provenance unknown → наблюдение) — native расписание
  B  та же база + pi4 DWD (Euler, max_raw_t=.960, final_step_size_scale=.6)
  C  10Eros orthfix (Turbo влита, подтверждено метаданными) — native 8 шагов LCM/simple
  D  10Eros orthfix + pi4 DWD
Сравнивать сначала B/D (оба pi4), затем A/B и C/D как контроли.

Запуск:
  python dev/experiments/pi4_overexposure_probe.py --list
  python dev/experiments/pi4_overexposure_probe.py --cases A,B,C,D --commit
"""
from __future__ import annotations

import argparse
import json
import os
import time
import uuid
from pathlib import Path
from urllib.request import Request, urlopen

API = os.environ.get("H3LAB_API", "http://127.0.0.1:8188")
BASE = Path(os.environ.get("COMFYUI_PATH", r"H:\ComfyUI-Easy-Install\ComfyUI"))
from pathlib import Path as _P0
import os as _o0
REPORT = _P0(_o0.environ.get("COMFYUI_PATH") or r"H:/ComfyUI-Easy-Install/ComfyUI") / "output" / "h3labstudio" / "_exp" / "pi4_overexposure_status.json"
REPORT.parent.mkdir(parents=True, exist_ok=True)
CLIP_STATS = BASE / "output" / "h3labstudio" / "_clip_stats.jsonl"

BASES = {
    "handtie": dict(model=r"video\H3\handtie_v2Sing_hybrid_anatomy_int8_convrot.safetensors",
                    provenance="h3_smm_base = fl2va_pruned_bf16 + Singularity_ref2va_v2_bf16 + anatomy-мерж лор (Turbo не заявлена)"),
    # denomix и cleantie исключены владельцем 2026-12-01
    "singularity": dict(model=r"video\H3\Minimax-h3_Singularity_ref2va_Pruned_v1.3_int8.safetensors",
                        provenance="метаданных нет → чистая база НЕ подтверждена"),
    "10eros": dict(model=r"video\H3\10Eros_Max_8stepTurbo_v1.0_ref2va_orthfix_int8.safetensors",
                   provenance="Turbo влита: source_a=minimax_h3_ref2va_pruned_bf16, source_b=10Eros_Max_8stepTurbo_v1.0_hybrid + orth patch"),
}

CASES = {
    "A": dict(base="handtie", steps=8, sampler="lcm", scheduler="simple", piflow=0,
              label="база (не-турбо гибрид), 8 шагов LCM/simple"),
    "B": dict(base="handtie", steps=4, sampler="euler", scheduler="simple", piflow=4,
              label="clean-база + pi4 DWD (4 оценки модели)"),
    "C": dict(base="10eros", steps=8, sampler="lcm", scheduler="simple", piflow=0,
              label="10Eros (Turbo влита), native 8 шагов LCM/simple"),
    "D": dict(base="10eros", steps=4, sampler="euler", scheduler="simple", piflow=4,
              label="10Eros (Turbo влита) + pi4 DWD"),
}


def api(path, data=None, timeout=30):
    payload = None if data is None else json.dumps(data, ensure_ascii=False).encode("utf-8")
    req = Request(API + path, data=payload,
                  headers={"Content-Type": "application/json"} if data is not None else {})
    with urlopen(req, timeout=timeout) as response:
        return json.load(response)


def prompt_text():
    import sys
    sys.path.insert(0, str(Path(__file__).parent))
    from pi_ref2va_matrix import PROMPTS  # type: ignore
    return PROMPTS[10]


def idle():
    if api("/queue").get("queue_running") or api("/queue").get("queue_pending"):
        return False
    current = (api("/h3lab/runs").get("data") or {}).get("current") or {}
    return current.get("status") != "running"


def build(case, frames, width, height, seed, ref_image, cache):
    spec = CASES[case]
    base = BASES[spec["base"]]
    project_id = f"pi4ox_{case}_{spec['base']}_{frames}f_{uuid.uuid4().hex[:9]}"
    settings = {
        "res_mode": "custom", "width": width, "height": height, "aspect": "9:16",
        "quality": "final", "final_mode": "full", "denoise": 1.0,
        "steps": spec["steps"], "piflow_steps": spec["piflow"], "piflow_lora2": "", "piflow_lora4": "",
        "cfg": 1, "sampler": spec["sampler"], "scheduler": spec["scheduler"],
        "shift_video": 12, "shift_audio": 3, "seed": seed,
        "cache": True, "preview_suppress": True,   # пак требует кэш для раздельных операций (см. model_group_matrix)
        "model_preset": "main",
        "overlap_blocks": 0, "lock_overlap": True, "continuation_method": "cut",
        "continuity_ref": False, "unload_text_encoder": False,
        "accel": {"attention": "kitchen", "sparse": False, "spark": False, "veda": False,
                  "teacache": False, "compile": False},
    }
    preset = {"name": f"pi4ox {case}", "base": "unet", "model": base["model"], "dtype": "default",
              "clip": "Minimaxh3QPFixed_comfyQuants_int8.safetensors",
              "vae": "minimax_h3_video_vae_fp16.safetensors",
              "audio_vae": "minimax_h3_audio_vae_fp32.safetensors", "loras": []}
    project = {
        "id": project_id, "name": f"PI4OX {case} {spec['base']} {frames}f {width}x{height}",
        "run": {"only": 0, "upto": 0, "kind": "full", "operation": "generate"},
        "settings": settings, "model_presets": {"main": preset},
        "assets": [{"id": "refperson", "name": "Reference person", "file": ref_image,
                    "type": "input", "subfolder": "", "category": "character"}],
        "segments": [{"id": "seg01", "link": "cut", "frames": frames,
                      "prompt": prompt_text(), "refs": ["refperson"]}],
    }
    return ({"prompt": {"88": {"class_type": "ZL_H3ZeroStudioLab",
                               "inputs": {"project": json.dumps(project, ensure_ascii=False)}}},
             "client_id": "h3lab-pi4ox-" + uuid.uuid4().hex}, project_id, project, base)


def clip_stats_since(mark):
    """Сырые float-статистики, записанные после метки времени (или все, если файла не было)."""
    if not CLIP_STATS.exists():
        return None
    lines = [json.loads(l) for l in CLIP_STATS.read_text(encoding="utf-8").splitlines() if l.strip()]
    fresh = [l for l in lines if l.get("t", "") >= mark] if mark else lines
    return fresh[-1] if fresh else None


def save(rows):
    draft = REPORT.with_suffix(".json.tmp")
    draft.write_text(json.dumps(rows, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(draft, REPORT)


def wait_done(prompt_id, timeout_s=5400):
    started = time.time()
    while time.time() - started < timeout_s:
        hist = api(f"/history/{prompt_id}")
        entry = hist.get(prompt_id) if isinstance(hist, dict) else None
        if entry:
            status = entry.get("status") or {}
            if status.get("completed") or status.get("status_str") in ("success", "error"):
                return entry
        time.sleep(10)
    raise TimeoutError("prompt " + prompt_id)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cases", default="A,B,C,D")
    ap.add_argument("--frames", type=int, default=124)
    ap.add_argument("--width", type=int, default=768)
    ap.add_argument("--height", type=int, default=1344)
    ap.add_argument("--seed", type=int, default=424242)
    ap.add_argument("--ref", default="ref_person2.png")
    ap.add_argument("--cache", action="store_true", help="разрешить AV-кэш (по умолчанию выключен)")
    ap.add_argument("--commit", action="store_true")
    ap.add_argument("--list", action="store_true")
    args = ap.parse_args()

    if args.list:
        for k, v in CASES.items():
            b = BASES[v["base"]]
            print(f"{k}  {v['label']}\n     модель: {b['model']}\n     provenance: {b['provenance']}")
        return

    rows = json.loads(REPORT.read_text(encoding="utf-8")) if REPORT.exists() else []
    for case in [c.strip().upper() for c in args.cases.split(",") if c.strip()]:
        payload, project_id, project, base = build(case, args.frames, args.width, args.height,
                                                   args.seed, args.ref, args.cache)
        s = project["settings"]
        row = {"t": time.strftime("%Y-%m-%d %H:%M:%S"), "case": case, "base": CASES[case]["base"],
               "provenance": base["provenance"], "frames": args.frames,
               "resolution": [args.width, args.height], "seed": args.seed,
               "steps": s["steps"], "piflow_steps": s["piflow_steps"], "sampler": s["sampler"],
               "scheduler": s["scheduler"], "attention": s["accel"]["attention"], "cache": s["cache"],
               "status": "dry"}
        if not args.commit:
            rows.append(row)
            print("DRY", case, json.dumps({k: row[k] for k in ("base", "steps", "piflow_steps", "sampler")}))
            continue
        while not idle():
            time.sleep(15)
        mark = time.strftime("%Y-%m-%d %H:%M:%S")
        started = time.time()
        row["prompt_id"] = api("/prompt", payload)["prompt_id"]
        row["status"] = "queued"
        rows.append(row)
        save(rows)
        print("QUEUED", case, row["prompt_id"], flush=True)
        try:
            entry = wait_done(row["prompt_id"])
            failed = [m for m in ((entry.get("status") or {}).get("messages") or []) if m[0] == "execution_error"]
            row["status"] = "error" if failed else "success"
            row["runtime_s"] = round(time.time() - started, 2)
            row["error"] = json.dumps(failed, ensure_ascii=False)[:600] if failed else None
        except Exception as exc:
            row["status"] = "timeout"
            row["runtime_s"] = round(time.time() - started, 2)
            row["error"] = str(exc)[:300]
        row["clip_stats"] = clip_stats_since(mark)
        print("DONE", case, row["status"], row.get("runtime_s"), json.dumps(row.get("clip_stats") or {}, ensure_ascii=False)[:220], flush=True)
        save(rows)
    print("PROBE_DONE", REPORT, flush=True)


if __name__ == "__main__":
    main()
