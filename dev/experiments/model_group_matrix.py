"""Матрица по доступным локальным H3-чекпоинтам: турбо / не турбо / совместимые с pi-Flow.

Классификация сделана по метаданным safetensors и раскладке AdaLN, а не по имени:
  group=turbo   — Turbo влита (подтверждено метаданными или самим именем сборки)
  group=pi      — 48+ AdaLN-блоков 96768x8 → структурно совместимы с pi-H3 DWD
  group=native  — ни turbo, ни pi: обычное расписание

Первый проход — один Cut-отрезок 124 кадра, 768x1344, dense attention (PyTorch SDPA),
без Spark/VEDA/SLA, AV-кэш выключен: изолируем модель/квантизацию.
Турбо-модели идут 8 шагов LCM/simple + VSA 10 % start 0.2 (как просил владелец),
pi-совместимые — 4 шага Euler (DWD), остальные — обычное расписание.

  python dev/experiments/model_group_matrix.py --list
  python dev/experiments/model_group_matrix.py --groups turbo,pi --commit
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
REPORT = _P0(_o0.environ.get("COMFYUI_PATH") or r"H:/ComfyUI-Easy-Install/ComfyUI") / "output" / "h3labstudio" / "_exp" / "model_group_status.json"
REPORT.parent.mkdir(parents=True, exist_ok=True)

# name -> (файл, группа, шаги, сэмплер, piflow, provenance)
MODELS = {
    # --- Turbo влита ---
    "10eros": ("video\\H3\\10Eros_Max_8stepTurbo_v1.0_ref2va_orthfix_int8.safetensors", "turbo", 8, "lcm", 0,
               "метаданные: source_a=minimax_h3_ref2va_pruned_bf16, source_b=10Eros_Max_8stepTurbo_v1.0_hybrid, alpha=1.0, + ref2va_orth_patch"),
    "hybrid_turbo_v3": ("video\\H3\\minimax_h3_hybrid_Turbo V3.0_RefGate_Pruned_INT8.safetensors", "turbo", 8, "lcm", 0,
                        "имя сборки + prompt-метаданные: unet = minimax_h3_hybrid_Turbo V3.0_RefGate_Pruned_BF16; AdaLN 96768x17 → pi4 закрыт"),
    "refgate_convrot": ("video\\H3\\RefGate_Pruned_INT8_convrot.safetensors", "turbo", 8, "lcm", 0,
                        "prompt-метаданные: unet = minimax_h3_hybrid_plan2a_video_attn_gate075to100_pruned_f32curve (гибрид FL2VA+Ref2VA, слово Turbo в метаданных отсутствует); AdaLN 96768x17 → pi4 закрыт"),
    # --- совместимы с pi-Flow (DWD) ---
    # denomix исключён владельцем 2026-12-01 (файл убран из models/)
    "singularity_pruned": ("video\\H3\\Minimax-h3_Singularity_ref2va_Pruned_v1.3_int8.safetensors", "pi", 4, "euler", 4,
                           "метаданных нет → наблюдение"),
    "cleantie": ("video\\H3\\cleantie_v2Sing_hybrid_base_int8_convrot.safetensors", "pi", 4, "euler", 4,
                 "ВРЕМЕННО возвращена из _waste для проверки VEDA (владелец); ранее исключена по вердикту речи"),
    "handtie": ("video\\H3\\handtie_v2Sing_hybrid_anatomy_int8_convrot.safetensors", "pi", 4, "euler", 4,
                "h3_smm_base как у cleantie + h3_smm_anatomy_merge (FP32 линейная сумма лор)"),
    "s3_raw": ("video\\H3\\s3_raw_int8.safetensors", "pi", 4, "euler", 4,
               "только _quantization_metadata; происхождение неизвестно → наблюдение"),
    "quantfunc_int4": ("video\\H3\\minimax_h3_ref2va_quantfunc_int4_r64_base.safetensors", "pi", 4, "euler", 4,
                       "INT4 (quantfunc_*) — конфаундер квантизации, сравнивать только как отдельную ветку"),
    # --- добавлено 2026-12-01 по просьбе владельца ---
    "refdelta": ("video\\H3\\MiniMax-H3-Pruned-Ref-Delta-Fused-r1024-comfy-int8-convrot.safetensors", "pi", 4, "euler", 4,
                 "конвертация diffusers MiniMax-H3 transformer (xmarre), источник MiniMax-H3-Pruned-Ref-Delta-Fused-r1024-comfy, int8 per-channel + convrot; turbo НЕ заявлена → самый чистый non-turbo Ref pruned кандидат"),
    "motiontie": ("video\\H3\\motiontie_v2Sing_hybrid_turbo_int8_minmaxxed.safetensors", "turbo", 8, "lcm", 0,
                  "h3_smm_distillation_bake: turbo_lora=arm1_v3_EmpiricalAudioNull_FlashGen64_Pika_DMAD, strength 1.0; база fl2va_pruned + Singularity_ref2va; int8_hq → turbo ВЛИТА (подтверждено метаданными)"),
    # --- ни turbo, ни pi ---
    "singularity_full": ("video\\H3\\Minimax-h3_Singularity_ref2va_v1.3_int8.safetensors", "native", 8, "euler", 0,
                         "не pruned (AdaLN 10752x2688), не turbo"),
}

VSA = {"sparse": True, "sparse_method": "vsa", "sparse_keep": 10, "sparse_start": 0.2}


VEDA: dict = {"predictor": ""}
PROMPT_INDEX: dict = {"i": 10}       # --veda: путь предиктора Veda ("" = выключено)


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
        except Exception as exc:            # сервер перезапускается — ждём и пробуем снова
            last = exc
            time.sleep(10 * (i + 1))
    raise last


def idle():
    if api("/queue").get("queue_running") or api("/queue").get("queue_pending"):
        return False
    current = (api("/h3lab/runs").get("data") or {}).get("current") or {}
    return current.get("status") != "running"


def prompt_text(index=None):
    import sys
    sys.path.insert(0, str(Path(__file__).parent))
    import pi_ref2va_matrix as _p  # type: ignore
    if index == 11:                      # батарея омографов (отдельная серия, основной промпт не трогаем)
        return _p.HOMOGRAPHS
    return _p.PROMPTS[10]


def build(key, frames, width, height, seed, ref_image, sparse, steps=None, sampler=None, piflow=None):
    model, group, _steps, _sampler, _piflow, _ = MODELS[key]
    steps = _steps if steps is None else steps
    sampler = _sampler if sampler is None else sampler
    piflow = _piflow if piflow is None else piflow
    # имя каталога само описывает режим: grp_<модель>_<шаги><сэмплер>_<кадры>f_<хеш>
    _tag = (f"pi{piflow}" if piflow else f"{steps}{sampler[:4]}")
    project_id = f"grp_{key}_{_tag}_{frames}f_{uuid.uuid4().hex[:9]}"
    settings = {
        "res_mode": "custom", "width": width, "height": height, "aspect": "9:16",
        "quality": "final", "final_mode": "full", "denoise": 1.0,
        "steps": steps, "piflow_steps": piflow, "piflow_lora2": "", "piflow_lora4": "",
        "cfg": 1, "sampler": sampler, "scheduler": "simple",
        "shift_video": 12, "shift_audio": 3, "seed": seed,
        # пак требует включённый кэш отрезков для раздельных операций; свежие project id = свежие кэши
        "cache": True, "preview_suppress": True, "model_preset": "main",
        "overlap_blocks": 0, "lock_overlap": True, "continuation_method": "cut",
        "continuity_ref": False, "unload_text_encoder": False,
        # dense baseline = Comfy Kitchen (правило владельца: SDPA не рассматривать)
        "accel": {"attention": "kitchen", "sparse": False, "spark": False,
                  "veda": bool(VEDA["predictor"]), "veda_predictor": VEDA["predictor"],
                  "teacache": False, "compile": False, **sparse},
    }
    preset = {"name": f"grp {key}", "base": "unet", "model": model, "dtype": "default",
              "clip": "Minimaxh3QPFixed_comfyQuants_int8.safetensors",
              "vae": "minimax_h3_video_vae_fp16.safetensors",
              "audio_vae": "minimax_h3_audio_vae_fp32.safetensors", "loras": []}
    project = {
        "id": project_id, "name": f"GRP {group} {key} {_tag} {frames}f {width}x{height}",
        "run": {"only": 0, "upto": 0, "kind": "full", "operation": "generate"},
        "settings": settings, "model_presets": {"main": preset},
        "assets": [{"id": "refperson", "name": "Reference person", "file": ref_image,
                    "type": "input", "subfolder": "", "category": "character"}],
        "segments": [{"id": "seg01", "link": "cut", "frames": frames,
                      "prompt": prompt_text(PROMPT_INDEX["i"]), "refs": ["refperson"]}],
    }
    return ({"prompt": {"88": {"class_type": "ZL_H3ZeroStudioLab",
                               "inputs": {"project": json.dumps(project, ensure_ascii=False)}}},
             "client_id": "h3lab-grp-" + uuid.uuid4().hex}, project_id, project, group)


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
    raise TimeoutError(prompt_id)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--groups", default="turbo,pi,native", help="какие группы гнать")
    ap.add_argument("--only", default="", help="через запятую конкретные ключи моделей")
    ap.add_argument("--frames", type=int, default=124)
    ap.add_argument("--width", type=int, default=768)
    ap.add_argument("--height", type=int, default=1344)
    ap.add_argument("--seed", type=int, default=424242)
    ap.add_argument("--prompt-index", type=int, default=10, help="10 = основной промпт (зафиксирован), 11 = батарея омографов")
    ap.add_argument("--ref", default="ref_person2.png", help="референс (по умолчанию — нормальный портрет анфас, решение владельца)")
    ap.add_argument("--no-sparse", action="store_true", help="не включать VSA для турбо-моделей")
    ap.add_argument("--veda", nargs="?", const="minimax_h3_r2va_veda_preview_fp8.safetensors", default="",
                    help="включить Veda на плотном бэкенде; необязательный путь предиктора")
    ap.add_argument("--steps", type=int, default=0, help="переопределить число шагов (максимум 12 — правило владельца)")
    ap.add_argument("--sampler", default="", help="переопределить сэмплер")
    ap.add_argument("--piflow", type=int, default=-1, help="переопределить piflow_steps (0 = обычный H3)")
    ap.add_argument("--commit", action="store_true")
    ap.add_argument("--list", action="store_true")
    args = ap.parse_args()
    VEDA["predictor"] = args.veda or ""
    PROMPT_INDEX["i"] = args.prompt_index

    if args.list:
        for k, (f, g, st, sm, pf, prov) in MODELS.items():
            print(f"{g:6} {k:18} steps={st:<3} sampler={sm:<13} piflow={pf}  {f}")
            print(f"       provenance: {prov}")
        return

    want = {g.strip() for g in args.groups.split(",") if g.strip()}
    only = {o.strip() for o in args.only.split(",") if o.strip()}
    keys = [k for k, v in MODELS.items() if (v[1] in want) and (not only or k in only)]
    rows = json.loads(REPORT.read_text(encoding="utf-8")) if REPORT.exists() else []
    print("PLAN:", ", ".join(keys), flush=True)

    for key in keys:
        model, group, steps, sampler, piflow, prov = MODELS[key]
        sparse = {} if (args.no_sparse or group != "turbo") else dict(VSA)
        payload, project_id, project, group = build(key, args.frames, args.width, args.height,
                                                    args.seed, args.ref, sparse, args.steps or None,
                                                    args.sampler or None, None if args.piflow < 0 else args.piflow)
        if int(project["settings"]["steps"]) > 12:
            raise SystemExit("20 шагов не используем: у этих чекпоинтов turbo влита (правило владельца)")
        eff = json.loads(project["settings"] and "{}" or "{}") or {}
        eff = {k: project["settings"][k] for k in ("steps", "sampler", "piflow_steps")}
        row = {"t": time.strftime("%Y-%m-%d %H:%M:%S"), "model_key": key, "group": group, "file": model,
               "provenance": prov, "frames": args.frames, "resolution": [args.width, args.height],
               "seed": args.seed, "steps": eff["steps"], "sampler": eff["sampler"], "piflow_steps": eff["piflow_steps"],
               "sparse": sparse or None, "veda": VEDA["predictor"] or None, "status": "dry"}
        if not args.commit:
            rows.append(row)
            print("DRY", group, key, json.dumps({k: row[k] for k in ("steps", "sampler", "piflow_steps")}))
            continue
        while not idle():
            time.sleep(15)
        started = time.time()
        row["prompt_id"] = api("/prompt", payload)["prompt_id"]
        row["status"] = "queued"
        rows.append(row)
        save(rows)
        print("QUEUED", group, key, row["prompt_id"], flush=True)
        try:
            entry = wait_done(row["prompt_id"])
            failed = [m for m in ((entry.get("status") or {}).get("messages") or []) if m[0] == "execution_error"]
            row["status"] = "error" if failed else "success"
            row["runtime_s"] = round(time.time() - started, 2)
            row["error"] = json.dumps(failed, ensure_ascii=False)[:500] if failed else None
        except Exception as exc:
            row["status"] = "timeout"
            row["runtime_s"] = round(time.time() - started, 2)
            row["error"] = str(exc)[:300]
        print("DONE", group, key, row["status"], row.get("runtime_s"), flush=True)
        save(rows)
    print("GROUP_MATRIX_DONE", REPORT, flush=True)


if __name__ == "__main__":
    main()
