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
import re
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
    "lock3": dict(link="extend", overlap_blocks=3, lock_overlap=True, label="Extend, overlap 3 blocks (56 px)"),
    "lock2": dict(link="extend", overlap_blocks=2, lock_overlap=True,  label="Extend, overlap 2 блока, стык залочен"),
    "free2": dict(link="extend", overlap_blocks=2, lock_overlap=False, label="Extend, overlap 2 блока, стык не залочен"),
    "ov1":   dict(link="extend", overlap_blocks=1, lock_overlap=True,  label="Extend, overlap 1 блок"),
    "cut":   dict(link="cut",    overlap_blocks=0, lock_overlap=True,  label="Cut: каждый отрезок с нуля"),
}


# --- Двухпроходные профили (задача «лучший 2-pass режим продолжения») -------------------------
# hires1 / alt — ровно то, что делают кнопки интерфейса applyHiResWinner(1|2); eros_* — кнопки
# applyErosProfile(vsa|sla). Значения не «по мотивам», а переписаны из web/js/h3s_settings.js.
TWOPASS = {
    "hires1": dict(                                 # ★ «Рекомендуемые параметры» (applyHiResWinner(1))
        final_mode="refine", steps=8, cfg=1, denoise=1, sampler="euler", scheduler="beta57",
        draft_scale=0.55, draft_steps=8, draft_cfg=0, draft_sampler="euler", draft_scheduler="beta57",
        refine_steps=3, refine_cfg=0, refine_schedule_mode="basic", refine_denoise=0.30, refine_sigma=0.30,
        refine_sampler="euler", refine_scheduler="beta57", upscale_method="learned"),
    "alt": dict(                                    # «Альтернативный профиль» (applyHiResWinner(2))
        final_mode="refine", steps=8, cfg=1, denoise=1, sampler="euler", scheduler="beta57",
        draft_scale=0.55, draft_steps=8, draft_cfg=0, draft_sampler="euler", draft_scheduler="beta57",
        refine_steps=3, refine_cfg=0, refine_schedule_mode="basic", refine_denoise=0.30, refine_sigma=0.30,
        refine_sampler="er_sde", refine_scheduler="simple", upscale_method="learned"),
    "eros": dict(                                   # «Тестовый режим · Eros 2 прохода (турбо)»
        final_mode="refine", steps=8, cfg=1, denoise=1, sampler="lcm", scheduler="simple",
        draft_scale=0.55, draft_steps=8, draft_cfg=0, draft_sampler="lcm", draft_scheduler="simple",
        refine_steps=3, refine_cfg=0, refine_schedule_mode="basic", refine_denoise=0.30, refine_sigma=0.30,
        refine_sampler="lcm", refine_scheduler="linear_quadratic", upscale_method="learned"),
    "hires_ee": dict(                               # 8 euler/simple → 3 euler/simple
        final_mode="refine", steps=8, cfg=1, denoise=1, sampler="euler", scheduler="simple",
        draft_scale=0.55, draft_steps=8, draft_cfg=0, draft_sampler="euler", draft_scheduler="simple",
        refine_steps=3, refine_cfg=0, refine_schedule_mode="basic", refine_denoise=0.30, refine_sigma=0.30,
        refine_sampler="euler", refine_scheduler="simple", upscale_method="learned"),
    "hires_es": dict(                               # 8 er_sde/simple → 3 er_sde/simple
        final_mode="refine", steps=8, cfg=1, denoise=1, sampler="er_sde", scheduler="simple",
        draft_scale=0.55, draft_steps=8, draft_cfg=0, draft_sampler="er_sde", draft_scheduler="simple",
        refine_steps=3, refine_cfg=0, refine_schedule_mode="basic", refine_denoise=0.30, refine_sigma=0.30,
        refine_sampler="er_sde", refine_scheduler="simple", upscale_method="learned"),
}
# Low/High 4+4 задаётся парой масштаб/denoise; профиль только выставляет их.
LOWHIGH = {"lh060": (0.60, 0.65), "lh065": (0.65, 0.65), "lh070": (0.70, 0.65)}
# Выбор профиля/каталога рецептов из main() (в build() объект argparse не виден).
TWOPASS_SEL = {"tag": ""}
RECIPE_OUT = {"dir": ""}

# Режимы генерации.
GENS = {
    "pi2": dict(final_mode="full", steps=2, piflow_steps=2, scheduler="simple", sampler="euler", label="pi 2-step"),
    "t8lcm": dict(final_mode="full", steps=8, piflow_steps=0, scheduler="simple", sampler="lcm",
                  label="1 этап, 8 шагов, LCM/simple (встроенный turbo)"),
    "pi4":  dict(final_mode="full", steps=4, piflow_steps=4, scheduler="simple", sampler="euler", label="pi 4 шага (DWD)"),
    "t8":   dict(final_mode="full", steps=8, piflow_steps=0, scheduler="simple", sampler="euler", label="8 шагов (встроенный turbo)"),
    "luna": dict(final_mode="luna", steps=8, piflow_steps=0, scheduler="simple", sampler="euler", label="Low Res → High Res 4+4"),
}


_SPARSE: dict = {}
SPARK: dict = {"mode": "", "topk": 0.2}      # --spark fidelity|speed + --spark-topk
PROMPT: dict = {"i": 10}                     # 10 — замороженный, 12 — без плаката (для пережога)
VEDA: dict = {"on": False, "predictor": ""}  # --veda: плотный предиктор поверх Kitchen (заменяет Spark)
PER_SEG_SEED: dict = {"on": False}           # --per-segment-seed: своё шумовое поле на отрезок


def sparse_accel():
    """Разреженное внимание как в просьбе владельца: VSA 10% или SLA 13%, старт 0.2."""
    return dict(_SPARSE)


def spark_accel():
    """Spark H3 (плотный бэкенд kitchen): заменяет VSA/VEDA, поэтому они принудительно выключаются."""
    if not SPARK["mode"]:
        return {}
    return {"spark": True, "spark_mode": SPARK["mode"], "spark_topk": float(SPARK["topk"]),
            "spark_scope": "target-video", "spark_dense_backend": "kitchen",
            "veda": False, "sparse": False}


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
    import pi_ref2va_matrix as _pm  # type: ignore
    if PROMPT["i"] == 12:
        return _pm.NO_SIGN
    if PROMPT["i"] == 13:
        return _pm.STORY_CALM
    if PROMPT["i"] == 14:      # раскадровка: три шота со сменой ракурса (костыль против дрейфа)
        return _pm.SHOTS_MINI
    from pi_ref2va_matrix import PROMPTS  # type: ignore
    return PROMPTS[10 if seconds <= 12 else 15]


def idle():
    if api("/queue").get("queue_running") or api("/queue").get("queue_pending"):
        return False
    current = (api("/h3lab/runs").get("data") or {}).get("current") or {}
    return current.get("status") != "running"


def check_effective(settings):
    """Печатает и проверяет ФАКТИЧЕСКИЕ настройки так, как их нормализует пак (h3s_core ~921).

    Зачем: `continuation_method=protected|h3studio` принудительно включает lock_overlap, и
    запуск «без фиксации» на этих режимах недействителен — раньше это выяснялось уже после
    потраченного времени GPU. Печатаем нормализованные значения и падаем на противоречии.
    """
    eff = dict(settings)
    eff["res_mode"] = eff.get("res_mode") if eff.get("res_mode") in ("mp", "custom", "ratio") else "mp"
    eff["continuation_method"] = (eff.get("continuation_method")
                                  if eff.get("continuation_method") in ("protected", "overlap", "h3studio") else "h3studio")
    forced_lock = eff["continuation_method"] in ("protected", "h3studio")
    if forced_lock:
        eff["lock_overlap"] = True
    eff["piflow_steps"] = int(eff.get("piflow_steps") or 0)
    eff["piflow_reencode_overlap"] = eff.get("piflow_reencode_overlap") is True
    eff["context_carry"] = eff.get("context_carry") if eff.get("context_carry") in ("both", "keyframe", "latent") else "both"
    eff["latent_norm"] = (eff.get("latent_norm")
                          if eff.get("latent_norm") in ("mean", "mean_std", "full_mean_std", "channel") else "off")
    print("EFFECTIVE", json.dumps({k: eff.get(k) for k in
          ("res_mode", "width", "height", "continuation_method", "lock_overlap", "level_lock", "anchor",
           "overlap_blocks", "piflow_steps", "piflow_reencode_overlap", "context_carry", "latent_norm",
           "piflow_max_t", "piflow_final_scale", "pi_masked_hold", "motion_masked_hold", "pi_hold_denoise", "pi_dynamic_mask", "pi_context_prepare", "pi_audio_guide_only", "pi_nondwd", "pi_scene_ref", "video_ramp_frames", "high_mode", "ld_context", "ld_audio_frames", "ld_shift_blocks", "ld_anchor_strength", "ld_refine_independent")},
          ensure_ascii=False), flush=True)
    if forced_lock and settings.get("lock_overlap") is False:
        raise SystemExit("СТОП: continuation_method=" + eff["continuation_method"] +
                         " принудительно включает lock_overlap — запуск «без фиксации» недействителен. "
                         "Для честного теста без фиксации используйте continuation_method=overlap.")
    soft = float(eff.get("pi_hold_denoise") or 0)
    if soft and not (eff.get("piflow_steps") in (2,4) and eff.get("motion_masked_hold") is True
                     and eff.get("pi_masked_hold") is True and eff.get("lock_overlap") is True
                     and eff.get("context_carry") in ("latent","both")):
        raise SystemExit("Soft pi Masked Hold requires pi2/4, both hold flags, lock_overlap and latent context")
    if eff.get("pi_dynamic_mask") and not (
            eff.get("piflow_steps") in (2,4) and eff.get("motion_masked_hold") is True
            and eff.get("pi_masked_hold") is True and eff.get("lock_overlap") is True
            and eff.get("context_carry") == "latent" and eff.get("final_mode") == "full"
            and not soft and not eff.get("video_ramp_frames") and eff.get("latent_norm") == "off"):
        raise SystemExit("Dynamic pi mask requires single-pass pi2/4, locked latent Masked Hold, no soft/ramp/norm")
    prepare = eff.get("pi_context_prepare") or "off"
    if prepare != "off" and (eff.get("piflow_steps") not in (2,4) or not eff.get("piflow_reencode_overlap") or eff.get("latent_norm") != "off" or eff.get("pi_nondwd")):
        raise SystemExit("Prepared RGB context requires pi-DWD + reencode + latent_norm off")
    if prepare in ("history_anchor","history_first","wangp_history_window") and (eff.get("context_carry") != "keyframe" or eff.get("lock_overlap") or eff.get("motion_masked_hold")):
        raise SystemExit("History Anchor requires keyframe-only, overlap, no lock/mask")
    if eff.get("pi_audio_guide_only") and (eff.get("piflow_steps") not in (2,4) or eff.get("audio_seam_lock") is False):
        raise SystemExit("Audio Guide Only requires pi2/4 and audio_seam_lock enabled")
    if eff.get("pi_scene_ref") and (eff.get("piflow_steps") not in (2,4) or eff.get("continuity_ref",True)):
        raise SystemExit("Fixed Scene Ref requires pi2/4 and continuity_ref disabled")
    if eff.get("pi_nondwd") and (eff.get("piflow_steps") not in (2,4) or eff.get("piflow_reencode_overlap")):
        raise SystemExit("Non-DWD requires pi2/4 without RGB recycle for the first pilot")
    if eff.get("ld_context","off")!="off" or eff.get("ld_refine_independent"):
        if eff.get("continuation_method")!="overlap" or eff.get("lock_overlap") or eff.get("final_mode")=="luna" or eff.get("draft_from_final") or eff.get("motion_masked_hold") or eff.get("continuity_ref") or eff.get("latent_norm")!="off":
            raise SystemExit("LD pilot requires unlocked Overlap, no conflicting continuation options")
        if eff.get("ld_refine_independent") and eff.get("final_mode")!="refine":
            raise SystemExit("LD independent Pass 2 requires refine")
    return eff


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


EROS = {"mode": ""}


def build(which, gen, chain, segments, frames, mp):
    g, c = GENS[gen], CHAINS[chain]
    name = MODELS[which]
    project_id = f"ext_{chain}_{gen}_{which}_{segments}x{frames}_{uuid.uuid4().hex[:9]}"
    settings = {
        # Единая фикстура программы: 768x1344 (портрет). H3LAB_RES=mp включает старый путь
        # mp/16:9 — он нужен, чтобы точно воспроизвести геометрию уже снятых диагностических
        # прогонов (1344x750) и не ломать сравнение A/B/C.
        "res_mode": "mp" if os.environ.get("H3LAB_RES") == "mp" else "custom",
        "width": int(os.environ.get("H3LAB_W", "768")),
        "height": int(os.environ.get("H3LAB_H", "1344")),
        "aspect": "16:9" if os.environ.get("H3LAB_RES") == "mp" else "9:16", "megapixels": mp,
        "quality": "final", "final_mode": g["final_mode"], "denoise": 1.0,
        "steps": g["steps"], "piflow_steps": g["piflow_steps"], "piflow_lora4": "", "piflow_lora2": "",
        "cfg": 1, "sampler": g.get("sampler", "euler"), "scheduler": g["scheduler"],
        "shift_video": 12, "shift_audio": 3, "seed": 424242,
        "cache": True, "preview_suppress": True,
        "lowhigh_low_steps": 4, "lowhigh_scale": 0.60, "lowhigh_denoise": 0.65, "high_mode": "split",
        "model_preset": "main",
        "overlap_blocks": c["overlap_blocks"], "lock_overlap": c["lock_overlap"],
        # Валидные значения в паке: h3studio | protected | overlap. "extend" невалидно и молча
        # превращалось в h3studio — из-за этого диагностика «калибровка off» шла с калибровкой.
        "continuation_method": "h3studio" if c["link"] == "extend" else "cut",
        "continuity_ref": False, "audio_seam_lock": True, "audio_context_sec": 1,
        "unload_text_encoder": False,
        "accel": {"attention": "kitchen", "teacache": False, "compile": False,
                  **({"veda": True, "veda_predictor": VEDA["predictor"]} if VEDA["on"] else {"veda": False}),
                  **sparse_accel(), **spark_accel()},
    }
    settings.update(_overrides())          # --set level_lock=false,video_ramp_frames=4 ...
    settings.update(OVERRIDES.get("flags") or {})   # --context-carry / --latent-norm
    if EROS["mode"]:                       # профиль Eros 2 прохода, ровно как кнопка в настройках проекта
        _sla = EROS["mode"] == "sla"
        settings.update({
            "final_mode": "refine", "quality": "final", "cache": True,
            "steps": 8, "cfg": 1, "denoise": 1, "shift_video": 12, "shift_audio": 3,
            "sampler": "lcm", "scheduler": "simple", "sigmas": "",
            "draft_scale": 0.55, "draft_steps": 8, "draft_cfg": 0,
            "draft_sampler": "lcm", "draft_scheduler": "simple", "draft_sigmas": "",
            "refine_steps": 3, "refine_cfg": 0, "refine_schedule_mode": "basic",
            "refine_denoise": 0.30, "refine_sigma": 0.30, "refine_sampler": "lcm",
            "refine_scheduler": "linear_quadratic", "refine_sigmas": "", "refine_seed": -1,
            "upscale_method": "learned",
        })
        settings["accel"] = {**(settings.get("accel") or {}), "sparse": EROS["mode"] != "dense",
                             "sparse_keep": 13 if _sla else 10,
                             "sparse_method": "sla" if _sla else "vsa", "sparse_start": 0.2}
    tp = TWOPASS_SEL["tag"]
    if tp in LOWHIGH:
        sc, dn = LOWHIGH[tp]
        settings.update({"final_mode": "luna", "steps": 8, "cfg": 1, "denoise": 1,
                         "sampler": "euler", "scheduler": "simple", "piflow_steps": 0,
                         "lowhigh_low_steps": 4, "lowhigh_scale": sc, "lowhigh_denoise": dn,
                         "high_mode": "split"})
    elif tp in TWOPASS:
        settings.update({k: v for k, v in TWOPASS[tp].items()})
        settings["piflow_steps"] = 0          # двухпроходные профили — на turbo-чекпоинтах, без pi-DWD
        settings.update(_overrides())         # --set должен побеждать профиль (draft_scale и т.п.)
    effective = check_effective(settings)
    preset = {"name": f"{which} {gen} {chain}", "base": "unet", "model": name, "dtype": "default",
              "clip": "Minimaxh3QPFixed_comfyQuants_int8.safetensors",
              "vae": "minimax_h3_video_vae_fp16.safetensors",
              "audio_vae": "minimax_h3_audio_vae_fp32.safetensors", "loras": []}
    prompt = prompt_for(frames / 24)
    segs = []
    for i in range(segments):
        seg = {"id": f"seg{i + 1:02d}", "link": ("cut" if i == 0 else c["link"]), "frames": frames,
               "prompt": prompt, "refs": ["refperson"], "overlap_blocks": c["overlap_blocks"]}
        if PER_SEG_SEED["on"]:      # своё шумовое поле на отрезок (по умолчанию поле одно на весь фильм)
            seg["overrides"] = {"seed": int(settings["seed"]) + 9973 * i}
        segs.append(seg)
    project = {
        "id": project_id, "name": f"EXT {chain}/{gen} {which} {segments}x{frames}",
        # Inherit final_mode (Luna must not be overridden by kind="full").
        "run": {"only": -1, "upto": -1, "kind": "", "operation": "generate"},
        "settings": settings, "model_presets": {"main": preset},   # settings уже с учётом --set
        "assets": [{"id": "refperson", "name": "Reference person", "file": REF_IMAGE,
                    "type": "input", "subfolder": "", "category": "character"}],
        "segments": segs,
    }
    return {"prompt": {"88": {"class_type": "ZL_H3ZeroStudioLab",
                              "inputs": {"project": json.dumps(project, ensure_ascii=False)}}},
            "client_id": "h3lab-extend-matrix-" + uuid.uuid4().hex}, project_id, project


def dump_recipe(project_id, project):
    out = RECIPE_OUT["dir"]
    if not out:
        return None
    d = Path(out); d.mkdir(parents=True, exist_ok=True)
    f = d / f"{project_id}.json"
    f.write_text(json.dumps(project, ensure_ascii=False, indent=2), encoding="utf-8")
    return str(f)


def save(rows):
    draft = REPORT.with_suffix(".json.tmp")
    draft.write_text(json.dumps(rows, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(draft, REPORT)


def assemble_payload(project):
    """Финальная сборка цепочки: тот же проект, операция assemble (отрезки берутся из кэша)."""
    p = json.loads(json.dumps(project))
    p["run"] = dict(p.get("run") or {})
    p["run"]["operation"] = "assemble"
    p["run"]["kind"] = "full"
    return {"prompt": {"88": {"class_type": "ZL_H3ZeroStudioLab",
                              "inputs": {"project": json.dumps(p, ensure_ascii=False)}}},
            "client_id": "h3lab-assemble-" + uuid.uuid4().hex}, p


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


def segment_count(project_id, base=None):
    """Count distinct nonempty rendered segment videos in this run's own output."""
    folder = (Path(base) if base is not None else BASE) / "output" / "h3labstudio" / project_id
    if not folder.exists():
        return 0
    keys = set()
    for path in folder.glob("seg_*.mp4"):
        match = re.fullmatch(r"seg_([0-9a-f]{16})(?:_uncorrected)?[.]mp4", path.name)
        if match and path.is_file() and path.stat().st_size > 0:
            keys.add(match.group(1))
    return len(keys)


def record_segment_count(row, project_id, expected, base=None):
    try:
        count = segment_count(project_id, base)
    except OSError as exc:
        row["segments_check"] = str(exc)
        if row["status"] == "success":
            row["status"] = "unverified"
        return
    row["segments_on_disk"] = count
    if row["status"] == "success" and count != expected:
        row["status"] = "partial" if count < expected else "unverified"
        row["error"] = f"Found {count} of {expected} expected segments"
    elif row["status"] == "timeout":
        row["status"] = "timeout_partial" if count else "timeout_no_output"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="refgate", choices=sorted(MODELS))
    ap.add_argument("--gen", default="pi4", choices=sorted(GENS))
    ap.add_argument("--chains", default="lock2")
    ap.add_argument("--segments", type=int, default=3)
    ap.add_argument("--frames", type=int, default=124)
    ap.add_argument("--mp", type=float, default=1.0)
    ap.add_argument("--sparse", default="", help="разреженное внимание: 'vsa:10:0.2' или 'sla:13:0.2'")
    ap.add_argument("--spark", nargs="?", const="fidelity", default="", choices=["", "fidelity", "speed"],
                    help="Spark H3 поверх kitchen (заменяет VSA/VEDA): fidelity|speed")
    ap.add_argument("--spark-topk", type=float, default=0.2, help="доля блоков, считаемых плотно (по умолчанию 0.20)")
    ap.add_argument("--context-carry", default="both", choices=["both", "keyframe", "latent"],
                    help="канал передачи контекста: начальный латент, Keyframe или оба (по умолчанию both)")
    ap.add_argument("--latent-norm-alpha", type=float, default=1.0,
                    help="сила поканальной нормировки (1 = полная, 0.5 = половина); действует при --latent-norm channel")
    ap.add_argument("--twopass-profile", choices=sorted(list(TWOPASS) + list(LOWHIGH)), default="",
                    help="ровно то, что делают кнопки интерфейса: hires1/alt (applyHiResWinner), eros (applyErosProfile), lh* (Low/High)")
    ap.add_argument("--recipe-out", default="", help="каталог, куда сохранять JSON-рецепт ДО запуска генерации")
    ap.add_argument("--eros-profile", choices=["vsa", "sla", "dense"], default="",
                    help="профиль UI «Тестовый режим · Eros 2 прохода»: LCM 8 шагов черновик 0.55 → обученный апскейл → 3 шага linear_quadratic denoise 0.30")
    ap.add_argument("--per-segment-seed", action="store_true",
                    help="своё шумовое поле на каждый отрезок (проверка независимого шума сегментов)")
    ap.add_argument("--veda", action="store_true",
                    help="включить VEDA (плотный предиктор поверх Kitchen); путь можно задать H3LAB_VEDA_PREDICTOR")
    ap.add_argument("--pi-masked-hold", action="store_true",
                    help="разрешить motion_masked_hold на pi-пути (аналог WanGP Mask Denoising Mode: Grouped Rows)")
    ap.add_argument("--pi-context-prepare", choices=["off","taper_noise","color_anchor","history_anchor","history_first","freq_anchor_h25","freq_anchor_h50","freq_anchor_midhigh","freq_anchor_midhigh_color","local_anchor_luma","local_anchor_chroma","local_anchor_hotspot","local_anchor_protect","wangp_history_window"], default="off")
    ap.add_argument("--pi-audio-guide-only", action="store_true")
    ap.add_argument("--pi-nondwd", action="store_true")
    ap.add_argument("--pi-scene-ref", action="store_true")
    ap.add_argument("--pi-dynamic-mask", action="store_true", help="Experimental schedule-matched native video mask")
    ap.add_argument("--pi-hold-denoise", type=float, default=None,
                    help="Experimental native overlap mask denoise (0 hard hold, 0.01..0.95 soft)")
    ap.add_argument("--piflow-max-t", type=float, default=0.0,
                    help="стартовый уровень шума pi-DWD (0 = штатный: 0.960 для 4 шагов, 0.930 для 2)")
    ap.add_argument("--piflow-final-scale", type=float, default=0.0,
                    help="масштаб последнего шага расписания pi-DWD (0 = штатный 0.6)")
    ap.add_argument("--latent-norm", default="off", choices=["off", "mean", "mean_std", "full_mean_std", "channel"],
                    help="нормировка переносимого перекрытия по статистике 1-го отрезка")
    ap.add_argument("--prompt-index", type=int, default=10, choices=[10, 12, 13, 14],
                    help="10 — замороженный, 12 — без плаката, 13 — спокойный рассказ без моторики")
    ap.add_argument("--set", default="", help="переопределить настройки: level_lock=false,video_ramp_frames=4")
    ap.add_argument("--assemble", action="store_true",
                    help="собирать финальное видео из отрезков (по умолчанию ВЫКЛ: сборка очень долгая)")
    ap.add_argument("--no-assemble", action="store_true",
                    help="не делать финальную сборку цепочки (по умолчанию собираем всегда)")
    ap.add_argument("--commit", action="store_true", help="реально отправить в очередь")
    ap.add_argument("--list", action="store_true")
    args = ap.parse_args()
    TWOPASS_SEL["tag"] = args.twopass_profile
    RECIPE_OUT["dir"] = args.recipe_out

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
    SPARK.update({"mode": args.spark or "", "topk": args.spark_topk})
    PROMPT["i"] = args.prompt_index
    VEDA["on"] = bool(args.veda)
    PER_SEG_SEED["on"] = bool(args.per_segment_seed)
    VEDA["predictor"] = os.environ.get("H3LAB_VEDA_PREDICTOR", "")
    OVERRIDES.setdefault("flags", {})
    OVERRIDES["flags"] = {"context_carry": args.context_carry, "latent_norm": args.latent_norm,
                          "latent_norm_alpha": args.latent_norm_alpha}
    if args.pi_masked_hold:
        OVERRIDES["flags"]["pi_masked_hold"] = True
    if args.pi_dynamic_mask:
        OVERRIDES["flags"]["pi_dynamic_mask"] = True
    if args.pi_context_prepare != "off":
        OVERRIDES["flags"].update(pi_context_prepare=args.pi_context_prepare,piflow_reencode_overlap=True)
    if args.pi_audio_guide_only:
        OVERRIDES["flags"]["pi_audio_guide_only"] = True
    if args.pi_nondwd:
        OVERRIDES["flags"]["pi_nondwd"] = True
    if args.pi_scene_ref:
        OVERRIDES["flags"]["pi_scene_ref"] = True
    if args.pi_hold_denoise is not None:
        if not (args.pi_hold_denoise == 0 or 0.01 <= args.pi_hold_denoise <= 0.95):
            ap.error("--pi-hold-denoise must be 0 or 0.01..0.95")
        OVERRIDES["flags"]["pi_hold_denoise"] = args.pi_hold_denoise
    if args.piflow_max_t:
        OVERRIDES["flags"]["piflow_max_t"] = args.piflow_max_t
    if args.piflow_final_scale:
        OVERRIDES["flags"]["piflow_final_scale"] = args.piflow_final_scale
    OVERRIDES["raw"] = args.set or ""
    EROS["mode"] = args.eros_profile or ""
    rows = json.loads(REPORT.read_text(encoding="utf-8")) if REPORT.exists() else []
    print("MODEL", args.model, "| GEN", args.gen, "| segments", args.segments, "| frames", args.frames,
          "| MP", args.mp, "| commit", args.commit, flush=True)
    for chain in [c.strip() for c in args.chains.split(",") if c.strip()]:
        payload, project_id, project = build(args.model, args.gen, chain, args.segments, args.frames, args.mp)
        _rp = dump_recipe(project_id, project)
        if _rp:
            print("RECIPE", _rp, flush=True)
        row = {"t": time.strftime("%Y-%m-%d %H:%M:%S"), "chain": chain, "gen": args.gen, "model": args.model,
               "segments": args.segments, "frames": args.frames, "mp": args.mp,
               "project_id": project_id,
               "settings": dict(project["settings"]),
               "effective": check_effective(project["settings"]),
               "reference": REF_IMAGE, "prompt_index": args.prompt_index,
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
            # Прерванный прогон ComfyUI отдаёт status=success: сверяем, что все отрезки реально
            # записаны, иначе помечаем partial, чтобы обрывок не попал в выборку как полный тест.
            record_segment_count(row, project_id, args.segments)
        except Exception as exc:
            row["status"] = "timeout"
            row["runtime_s"] = round(time.time() - started, 2)
            row["error"] = str(exc)[:300]
            # Таймаут не означает, что отрезки не записались: сверяем каталог, как и для success.
            record_segment_count(row, project_id, args.segments)
        print("DONE", chain, row["status"], row.get("runtime_s"), flush=True)
        save(rows)
        # Журнал в режиме append: перезапись всего JSON терялась, если раннер снимали по ходу
        # (так пропали записи по ov1-прогонам). Дописываем построчно — обрыв их не стирает.
        with open(REPORT.with_suffix(".jsonl"), "a", encoding="utf-8") as fh:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
        if row["status"] == "success" and args.assemble and not args.no_assemble:
            # Решение владельца: во всех тестах на продолжение делаем сборку финала.
            while not idle():
                time.sleep(15)
            started_a = time.time()
            try:
                apayload, _aproj = assemble_payload(project)
                row["assemble_prompt_id"] = api("/prompt", apayload)["prompt_id"]
                aentry = wait_done(row["assemble_prompt_id"], timeout_s=3600)
                amsgs = ((aentry.get("status") or {}).get("messages") or [])
                afailed = [m for m in amsgs if m[0] == "execution_error"]
                afiles = []
                for node in (aentry.get("outputs") or {}).values():
                    for item in (node.get("videos") or []) + (node.get("gifs") or []) + (node.get("images") or []):
                        afiles.append("/".join(x for x in (item.get("subfolder"), item.get("filename")) if x))
                row["assembled"] = afiles
                row["assemble_status"] = "error" if afailed else "success"
                row["assemble_s"] = round(time.time() - started_a, 2)
                if afailed:
                    row["assemble_error"] = json.dumps(afailed, ensure_ascii=False)[:400]
            except Exception as exc:
                row["assemble_status"] = "timeout"
                row["assemble_error"] = str(exc)[:300]
            print("ASSEMBLED", chain, row.get("assemble_status"), row.get("assemble_s"), row.get("assembled"), flush=True)
            save(rows)
    print("MATRIX_DONE", REPORT, flush=True)


if __name__ == "__main__":
    main()
