"""H3ZeroStudio model downloads — own code.

Manifest of verified Hugging Face URLs (HEAD-checked), status via folder_paths,
streaming download into ComfyUI model folders with .part resume, cancel, progress.
"""
from __future__ import annotations

import hashlib
import json
import os
import threading
import time
import urllib.error
import urllib.request
from typing import Any

# ---------------------------------------------------------------- manifest
# size_bytes from real Content-Length HEAD responses (2026-11-04). Never invent URLs.
# filename = what we save as under the ComfyUI folder (may differ from HF basename).

MANIFEST: list[dict[str, Any]] = [
    {
        "id": "diffusion_fasth3",
        "group": "gen",
        "label": "Diffusion Model (FastH3 VSA DataFree 4-step INT8 ConvRot)",
        "folder": "diffusion_models",
        "filename": "minimax_h3_fastvideo_vsa_datafree_1300step_4step_int8_convrot.safetensors",
        "alternatives": [],
        "url": "https://huggingface.co/Kijai/MiniMax-H3-experimental/resolve/main/minimax_h3_fastvideo_vsa_datafree_1300step_4step_int8_convrot.safetensors",
        "size_bytes": 22898594920,
        "size_label": "~22.9 GB",
        "optional": False,
        "verified": True,
    },
    {
        "id": "text_encoder_qwen3vl",
        "group": "gen",
        "label": "Text Encoder (Qwen3VL 32B NVFP4)",
        "folder": "text_encoders",
        "filename": "qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors",
        "alternatives": [],
        "url": "https://huggingface.co/Comfy-Org/MiniMax-H3/resolve/main/text_encoders/qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors",
        "size_bytes": 15687142551,
        "size_label": "~15.7 GB",
        "optional": False,
        "verified": True,
    },
    {
        "id": "vae_video",
        "group": "gen",
        "label": "Video VAE (INT8 ConvRot)",
        "folder": "vae",
        "filename": "minimax_h3_video_vae_int8_convrot.safetensors",
        "alternatives": [
            "minimax_h3_video_vae_fp16.safetensors",
            "minimax_h3_video_vae_bf16.safetensors",
        ],
        "url": "https://huggingface.co/Comfy-Org/MiniMax-H3/resolve/main/vae/minimax_h3_video_vae_int8_convrot.safetensors",
        "size_bytes": 2811065184,
        "size_label": "~2.8 GB",
        "optional": False,
        "verified": True,
    },
    {
        "id": "vae_audio",
        "group": "gen",
        "label": "Audio VAE (FP32)",
        "folder": "vae",
        "filename": "minimax_h3_audio_vae_fp32.safetensors",
        "alternatives": [],
        "url": "https://huggingface.co/Comfy-Org/MiniMax-H3/resolve/main/vae/minimax_h3_audio_vae_fp32.safetensors",
        "size_bytes": 605254808,
        "size_label": "~0.6 GB",
        "optional": False,
        "verified": True,
    },
    {
        "id": "lora_turbo",
        "group": "gen",
        "label": "Turbo LoRA (4-step v0.1)",
        "folder": "loras",
        "filename": "minimax_h3_ref2v_turbo_4step_v0.1_comfyui_bf16.safetensors",
        "alternatives": [
            "minimax_h3_ref2v_turbo_4step_v0.1_comfyui_fp16.safetensors",
            "minimax_h3_ref2v_turbo_4step_v0.1_comfyui_resized_avg_rank_21_bf16.safetensors",
        ],
        "url": "https://huggingface.co/Comfy-Org/MiniMax-H3/resolve/main/loras/minimax_h3_ref2v_turbo_4step_v0.1_comfyui_bf16.safetensors",
        "size_bytes": 1956193000,
        "size_label": "~1.8 GB",
        "optional": False,
        "verified": True,
    },
    {
        "id": "latent_upscaler",
        "group": "upscale",
        "label": "Latent Upscaler 3D (conv_v1 FP16)",
        "folder": "latent_upscale_models",
        "filename": "minimax_h3_latent_upscaler_3d_conv_v1_fp16.safetensors",
        "alternatives": [
            "minimax_h3_latent_upscaler_3d_conv_v1_bf16.safetensors",
            "minimax_h3_latent_upscaler_3d_fp16.safetensors",
            "minimax_h3_latent_upscaler_3d_bf16.safetensors",
        ],
        "url": "https://huggingface.co/LBH-123-AI/Minimax_h3_latent_Upscaler/resolve/main/minimax_h3_latent_upscaler_3d_conv_v1/minimax_h3_latent_upscaler_3d_conv_v1_fp16.safetensors",
        "size_bytes": 690592672,
        "size_label": "~691 MB",
        "optional": False,
        "verified": True,
    },
    {
        "id": "relay_x2",
        "group": "upscale",
        "label": "RelayVSR x2 — модель (lightx2v INT8 ConvRot)",
        "folder": "diffusion_models",
        "filename": "relayvsr_x2_lightx2v_int8_convrot.safetensors",
        "alternatives": [],
        "url": "https://huggingface.co/Comfy-Org/RelayVSR/resolve/main/diffusion_models/relayvsr_x2_lightx2v_int8_convrot.safetensors",
        "size_bytes": 5163295248,
        "size_label": "~4.81 GB",
        "optional": False,
        "verified": True,
    },
    {
        "id": "relay_vae_x2",
        "group": "upscale",
        "label": "RelayVSR x2 — Flash VAE (FP32)",
        "folder": "vae",
        "filename": "relayvsr_flash_vae_x2_fp32.safetensors",
        "alternatives": [],
        "url": "https://huggingface.co/Comfy-Org/RelayVSR/resolve/main/vae/relayvsr_flash_vae_x2_fp32.safetensors",
        "size_bytes": 127759464,
        "size_label": "~122 MB",
        "optional": False,
        "verified": True,
    },
    {
        "id": "kandinsky_dit_int8",
        "group": "upscale",
        "label": "RelayVSR → тест: KandinskySR DiT (int8 ConvRot, видео 2 шага)",
        "folder": "diffusion_models",
        "filename": "kandinsky6_vsr_2.0_distilled2steps_int8_convrot.safetensors",
        "alternatives": [],
        "url": "https://huggingface.co/PedroMarinhoDev/Kandinsky-SR-ComfyUI/resolve/main/diffusion_models/kandinsky-sr/kandinsky6_vsr_2.0_distilled2steps_int8_convrot.safetensors",
        "size_bytes": 1956649720,
        "size_label": "~1.82 GB",
        "optional": True,
        "verified": True,
    },
    {
        "id": "kandinsky_kvae",
        "group": "upscale",
        "label": "KandinskySR — KVAE 3D (t4s16, bf16)",
        "folder": "vae",
        "filename": "kandinsky_kvae_3d_2.0_t4s16_bf16.safetensors",
        "alternatives": [],
        "url": "https://huggingface.co/PedroMarinhoDev/Kandinsky-SR-ComfyUI/resolve/main/vae/kandinsky-sr/kandinsky_kvae_3d_2.0_t4s16_bf16.safetensors",
        "size_bytes": 3477800630,
        "size_label": "~3.24 GB",
        "optional": True,
        "verified": True,
    },
    {
        "id": "kandinsky_lat_x2",
        "group": "upscale",
        "label": "KandinskySR — latent upscaler x2 (bf16)",
        "folder": "latent_upscale_models",
        "filename": "kandinsky6_sr_latent_upscaler_x2_bf16.safetensors",
        "alternatives": [],
        "url": "https://huggingface.co/PedroMarinhoDev/Kandinsky-SR-ComfyUI/resolve/main/latent_upscale_models/kandinsky-sr/kandinsky6_sr_latent_upscaler_x2_bf16.safetensors",
        "size_bytes": 1525535752,
        "size_label": "~1.42 GB",
        "optional": True,
        "verified": True,
    },
    {
        "id": "kandinsky_lat_x4",
        "group": "upscale",
        "label": "KandinskySR — latent upscaler x4 (bf16, нужен загрузчику как обязательный вход)",
        "folder": "latent_upscale_models",
        "filename": "kandinsky6_sr_latent_upscaler_x4_bf16.safetensors",
        "alternatives": [],
        "url": "https://huggingface.co/PedroMarinhoDev/Kandinsky-SR-ComfyUI/resolve/main/latent_upscale_models/kandinsky-sr/kandinsky6_sr_latent_upscaler_x4_bf16.safetensors",
        "size_bytes": 2887738800,
        "size_label": "~2.69 GB",
        "optional": True,
        "verified": True,
    },
    {
        "id": "taeh3",
        "group": "upscale",
        "label": "TAE Preview Decoder (taeh3)",
        "folder": "vae_approx",
        "filename": "taeh3.safetensors",
        "alternatives": [],
        "url": "https://huggingface.co/Kijai/MiniMax-H3-TAE/resolve/main/vae_approx/taeh3.safetensors",
        "size_bytes": 9791388,
        "size_label": "~9.8 MB",
        "optional": False,
        "verified": True,
    },
    {
        "id": "veda_predictor",
        "group": "accel",
        "label": "Veda Sparse Attention — предиктор (FP8)",
        "folder": "veda",
        "filename": "minimax_h3_t2va_veda_8nfe_600step_preview_fp8.safetensors",
        "alternatives": [
            "minimax_h3_r2va_veda_preview_fp8.safetensors",
        ],
        "url": "https://huggingface.co/Veda-Sparse/Minimax-H3-T2VA-Veda-8NFE-600Step-Preview/resolve/main/minimax_h3_t2va_veda_8nfe_600step_preview_fp8.safetensors",
        "size_bytes": 275415648,
        "size_label": "~275 MB",
        "optional": True,
        "verified": True,
    },
    {
        "id": "control_patch_int8",
        "group": "control",
        "label": "ControlNet Union 2.0 (MiniMax H3 Fun, INT8 ConvRot) — по умолчанию",
        "folder": "model_patches",
        "filename": "minimax_h3_fun_controlnet_union_2.0_pruned_int8_convrot.safetensors",
        "alternatives": ["minimax_h3_fun_controlnet_union_2.0_pruned_bf16.safetensors"],
        "url": "https://huggingface.co/Comfy-Org/MiniMax-H3/resolve/main/model_patches/minimax_h3_fun_controlnet_union_2.0_pruned_int8_convrot.safetensors",
        "size_bytes": 4531220608,
        "size_label": "~4.5 GB",
        "optional": True,
        "verified": True,
    },
    {
        "id": "control_patch_bf16",
        "group": "control",
        "label": "ControlNet Union 2.0 (BF16, альтернатива — точнее, больше VRAM)",
        "folder": "model_patches",
        "filename": "minimax_h3_fun_controlnet_union_2.0_pruned_bf16.safetensors",
        "alternatives": [],
        "url": "https://huggingface.co/Comfy-Org/MiniMax-H3/resolve/main/model_patches/minimax_h3_fun_controlnet_union_2.0_pruned_bf16.safetensors",
        "size_bytes": 8382288792,
        "size_label": "~8.4 GB",
        "optional": True,
        "verified": True,
    },
    {
        "id": "da3_small",
        "group": "control",
        "label": "Depth Anything 3 Small (глубина)",
        "folder": "geometry_estimation",
        "filename": "depth_anything_3_small.safetensors",
        "alternatives": [],
        "url": "https://huggingface.co/Comfy-Org/Depth-Anything-3/resolve/main/geometry_estimation/depth_anything_3_small.safetensors",
        "size_bytes": 137254980,
        "size_label": "~137 MB",
        "optional": True,
        "verified": True,
    },
    {
        "id": "da3_base",
        "group": "control",
        "label": "Depth Anything 3 Base (глубина, точнее)",
        "folder": "geometry_estimation",
        "filename": "depth_anything_3_base.safetensors",
        "alternatives": [],
        "url": "https://huggingface.co/Comfy-Org/Depth-Anything-3/resolve/main/geometry_estimation/depth_anything_3_base.safetensors",
        "size_bytes": 541524124,
        "size_label": "~542 MB",
        "optional": True,
        "verified": True,
    },
    {
        "id": "sdpose",
        "group": "control",
        "label": "SDPose WholeBody (поза)",
        "folder": "checkpoints",
        "filename": "sdpose_wholebody_fp16.safetensors",
        "alternatives": [],
        "url": "https://huggingface.co/Comfy-Org/SDPose/resolve/main/checkpoints/sdpose_wholebody_fp16.safetensors",
        "size_bytes": 1916645792,
        "size_label": "~1.9 GB",
        "optional": True,
        "verified": True,
    },
    {
        "id": "rtdetr",
        "group": "control",
        "label": "RT-DETR v4 (поиск людей для позы)",
        "folder": "diffusion_models",
        "filename": "rt_detr_v4-x-hgnet_fp16.safetensors",
        "alternatives": [],
        "url": "https://huggingface.co/Comfy-Org/SDPose/resolve/main/diffusion_models/rt_detr_v4-x-hgnet_fp16.safetensors",
        "size_bytes": 123968978,
        "size_label": "~124 MB",
        "optional": True,
        "verified": True,
    },
    {
        "id": "yunet",
        "group": "face",
        "label": "YuNet — поиск лиц (рефайн лица)",
        "folder": "detection",
        "filename": "face_detection_yunet_2023mar.onnx",
        "alternatives": [],
        "url": "https://huggingface.co/opencv/face_detection_yunet/resolve/main/face_detection_yunet_2023mar.onnx",
        "size_bytes": 232589,
        "size_label": "~233 KB",
        "optional": True,
        "verified": True,
    },
    {'id': 'whisper_tiny',
     'group': 'speech',
     'label': 'Whisper Tiny — быстрый черновой анализ пауз (многоязычный)',
     'folder': 'whisper',
     'filename': 'faster-whisper-tiny',
     'url': 'https://huggingface.co/Systran/faster-whisper-tiny/resolve/main/model.bin',
     'files': [{'filename': 'model.bin',
                'url': 'https://huggingface.co/Systran/faster-whisper-tiny/resolve/main/model.bin'},
               {'filename': 'config.json',
                'url': 'https://huggingface.co/Systran/faster-whisper-tiny/resolve/main/config.json'},
               {'filename': 'tokenizer.json',
                'url': 'https://huggingface.co/Systran/faster-whisper-tiny/resolve/main/tokenizer.json'}],
     'size_bytes': 78000000,
     'size_label': '~78 MB',
     'optional': True,
     'verified': True,
     'alternatives': []},
    {'id': 'whisper_base',
     'group': 'speech',
     'label': 'Whisper Base — баланс скорости и точности (многоязычный)',
     'folder': 'whisper',
     'filename': 'faster-whisper-base',
     'url': 'https://huggingface.co/Systran/faster-whisper-base/resolve/main/model.bin',
     'files': [{'filename': 'model.bin',
                'url': 'https://huggingface.co/Systran/faster-whisper-base/resolve/main/model.bin'},
               {'filename': 'config.json',
                'url': 'https://huggingface.co/Systran/faster-whisper-base/resolve/main/config.json'},
               {'filename': 'tokenizer.json',
                'url': 'https://huggingface.co/Systran/faster-whisper-base/resolve/main/tokenizer.json'}],
     'size_bytes': 149000000,
     'size_label': '~149 MB',
     'optional': True,
     'verified': True,
     'alternatives': []},
    {'id': 'whisper_small',
     'group': 'speech',
     'label': 'Whisper Small — точнее для русского вокала (многоязычный)',
     'folder': 'whisper',
     'filename': 'faster-whisper-small',
     'url': 'https://huggingface.co/Systran/faster-whisper-small/resolve/main/model.bin',
     'files': [{'filename': 'model.bin',
                'url': 'https://huggingface.co/Systran/faster-whisper-small/resolve/main/model.bin'},
               {'filename': 'config.json',
                'url': 'https://huggingface.co/Systran/faster-whisper-small/resolve/main/config.json'},
               {'filename': 'tokenizer.json',
                'url': 'https://huggingface.co/Systran/faster-whisper-small/resolve/main/tokenizer.json'}],
     'size_bytes': 486000000,
     'size_label': '~486 MB',
     'optional': True,
     'verified': True,
     'alternatives': []}
]

GROUPS = (
    ("gen", "MiniMax H3 (генерация)"),
    ("upscale", "Апскейл и превью"),
    ("accel", "Ускорители (опционально)"),
    ("control", "ControlNet и препроцессоры (опционально)"),
    ("face", "Рефайн лица (опционально)"),
    ("speech", "Распознавание слов — faster-whisper CPU (для «Серии»)"),
)

_UA = "H3ZeroStudio-models/1.0"
_SIZE_TOL = 0.10  # download completion only — NOT installed status
_lock = threading.RLock()
_jobs: dict[str, dict[str, Any]] = {}  # id -> job state


def manifest() -> list[dict[str, Any]]:
    return [dict(m) for m in MANIFEST]


def by_id(mid: str) -> dict[str, Any] | None:
    for m in MANIFEST:
        if m["id"] == mid:
            return dict(m)
    return None


def _folder_roots(kind: str) -> list[str]:
    """ComfyUI folder_paths roots for a model kind; empty if unavailable.

    On Windows / fresh installs some kinds (veda, latent_upscale_models) may be
    unregistered — we add models/<kind> under models_dir when possible.
    """
    try:
        import folder_paths
        try:
            roots = list(folder_paths.get_folder_paths(kind) or [])
        except KeyError:
            roots = []
        except Exception:
            roots = []
        if not roots:
            try:
                base = os.path.abspath(folder_paths.models_dir)
                candidate = os.path.join(base, kind)
                # register so later list/get calls see it (ComfyUI API)
                add = getattr(folder_paths, "add_model_folder_path", None)
                if callable(add):
                    try:
                        add(kind, candidate)
                    except Exception:
                        pass
                roots = [candidate]
            except Exception:
                roots = []
        return [os.path.abspath(r) for r in roots if r]
    except Exception:
        return []


def safe_target_path(folder: str, filename: str) -> str:
    """Absolute path under the first ComfyUI folder for `folder`. Rejects traversal."""
    if not folder or not filename:
        raise ValueError("folder/filename required")
    if os.path.isabs(filename) or ".." in filename.replace("\\", "/").split("/"):
        raise ValueError("unsafe filename")
    name = os.path.basename(filename.replace("\\", "/"))
    if not name or name != filename.replace("\\", "/").split("/")[-1]:
        raise ValueError("unsafe filename")
    # only allow simple relative names (no subdirs for safety unless single subpath segment is basename)
    if "/" in filename.replace("\\", "/") or "\\" in filename:
        raise ValueError("filename must be a bare name")
    roots = _folder_roots(folder)
    if not roots:
        raise ValueError(f"unknown model folder: {folder}")
    root = roots[0]
    os.makedirs(root, exist_ok=True)
    dest = os.path.abspath(os.path.join(root, name))
    if not (dest == root or dest.startswith(root + os.sep)):
        raise ValueError("path escapes model folder")
    return dest


def _download_download_size_ok(path: str, expected: int | None) -> bool:
    """Finished-download completeness only — never used for installed status."""
    if not path or not os.path.isfile(path):
        return False
    if not expected or expected <= 0:
        return os.path.getsize(path) > 0
    sz = os.path.getsize(path)
    return abs(sz - expected) <= expected * _SIZE_TOL


def _names_for(m: dict[str, Any]) -> list[str]:
    names = [m.get("filename")] + list(m.get("alternatives") or [])
    out, seen = [], set()
    for n in names:
        base = os.path.basename(str(n or "").replace("\\", "/")).strip()
        if not base:
            continue
        key = base.lower()
        if key in seen:
            continue
        seen.add(key)
        out.append(base)
    return out


def find_installed(folder: str, names, expected: int | None = None) -> str | None:
    """Presence-only: case-insensitive basename match among `names` in any root (recursive).

    `expected` is ignored (kept for call-site compat). Size never decides installed.
    """
    if isinstance(names, str):
        names = [names]
    elif isinstance(names, dict):
        names = _names_for(names)
    want = {os.path.basename(str(n).replace("\\", "/")).lower() for n in (names or []) if n}
    if not want:
        return None
    for root in _folder_roots(folder):
        if not root or not os.path.isdir(root):
            continue
        try:
            for entry in os.listdir(root):
                if entry.lower() in want:
                    p = os.path.join(root, entry)
                    if os.path.isfile(p):
                        return os.path.abspath(p)
        except OSError:
            pass
        try:
            for dirpath, _dns, filenames in os.walk(root):
                for entry in filenames:
                    if entry.lower() in want:
                        p = os.path.join(dirpath, entry)
                        if os.path.isfile(p):
                            return os.path.abspath(p)
        except OSError:
            pass
    return None


def _bundle_root(m: dict[str, Any]) -> str:
    return safe_target_path(m["folder"], m["filename"])


def _bundle_installed(m: dict[str, Any]) -> str | None:
    """All components must exist; a partial CTranslate2 directory is not a model."""
    root = _bundle_root(m)
    if all(os.path.isfile(os.path.join(root, f["filename"]))
           and os.path.getsize(os.path.join(root, f["filename"])) > 0 for f in m["files"]):
        return root
    return None


def _bundle_partial(m: dict[str, Any]) -> dict[str, Any] | None:
    root = _bundle_root(m)
    paths = [os.path.join(root, f["filename"]) for f in m["files"]]
    part_bytes = sum(os.path.getsize(p) for path in paths for p in (path, path + ".part")
                     if os.path.isfile(p))
    return {"bytes": part_bytes, "path": root} if part_bytes else None


def _bundle_discard(m: dict[str, Any]) -> dict[str, Any]:
    """Явная отмена пакета: .part убираем всегда, а готовые файлы — только если пакет НЕ полный.

    Раньше здесь удалялись лишь `.part`, поэтому уже скачанный `model.bin` оставался лежать рядом с
    недокачанным `config.json`, а каталог навсегда показывал «partial»: «Отменить и удалить» сообщала
    об успехе, но мусор оставался. Полностью установленный пакет не трогаем никогда — для него есть
    отдельное «Удалить», и случайная отмена не должна сносить рабочую модель.
    """
    root = _bundle_root(m)
    complete = _bundle_installed(m) is not None
    deleted, kept = [], []
    for f in m["files"]:
        path = os.path.join(root, f["filename"])
        part = path + ".part"
        if os.path.isfile(part) and _rm_part(part):
            deleted.append(os.path.basename(part))
        if complete:
            kept.append(os.path.basename(path))
        elif os.path.isfile(path):
            for _ in range(20):                        # Windows can hold the handle for a moment
                try:
                    os.remove(path)
                    deleted.append(os.path.basename(path))
                    break
                except OSError:
                    time.sleep(0.1)
    if not complete:
        try:
            os.rmdir(root)                             # only succeeds when nothing is left
        except OSError:
            pass
    return {"deleted": deleted, "kept": kept, "complete": complete}


def status_scan(items: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """Installed/missing (+ partial .part) for each manifest entry."""
    out = []
    installed = 0
    required_missing = 0
    for m in (items or MANIFEST):
        names = _names_for(m)
        path = _bundle_installed(m) if m.get("files") else find_installed(m["folder"], names)
        part = None
        try:
            if m.get("files"):
                part = _bundle_partial(m) if not path else None
            else:
                dest = safe_target_path(m["folder"], m["filename"])
                part_path = dest + ".part"
                if os.path.isfile(part_path):
                    part = {"bytes": os.path.getsize(part_path), "path": part_path}
        except OSError:
            part = None
        st = "installed" if path else ("partial" if part else "missing")
        if path:
            installed += 1
        elif not m.get("optional"):
            required_missing += 1
        job = _jobs.get(m["id"])
        found_name = os.path.basename(path) if path else None
        alt = bool(found_name and found_name.lower() != str(m["filename"]).lower())
        out.append({
            "id": m["id"],
            "group": m["group"],
            "label": m["label"],
            "folder": m["folder"],
            "filename": m["filename"],
            "alternatives": list(m.get("alternatives") or []),
            "url": m["url"] if m.get("verified") else None,
            "size_bytes": m.get("size_bytes"),
            "size_label": m.get("size_label"),
            "optional": bool(m.get("optional")),
            "verified": bool(m.get("verified")),
            "note": m.get("note"),
            "status": st,
            "path": path,
            "found_name": found_name,
            "found_alt": alt,
            "partial": part,
            "job": {k: job[k] for k in ("state", "downloaded", "total", "error", "speed", "started", "finished") if job and k in job} if job else None,
        })
    return {
        "groups": [{"id": gid, "label": lab} for gid, lab in GROUPS],
        "models": out,
        "counts": {"installed": installed, "total": len(out),
                   "required_total": sum(1 for m in (items or MANIFEST) if not m.get("optional")),
                   "required_missing": required_missing},
    }


# ---------------------------------------------------------------- download jobs

def _job_snapshot(mid: str) -> dict[str, Any] | None:
    with _lock:
        j = _jobs.get(mid)
        return dict(j) if j else None


def job_status(mid: str | None = None) -> dict[str, Any]:
    with _lock:
        if mid:
            j = _jobs.get(mid)
            return {"job": dict(j) if j else None}
        return {"jobs": {k: dict(v) for k, v in _jobs.items()}}


def _part_path(mid: str) -> str | None:
    m = by_id(mid)
    if not m:
        return None
    try:
        return safe_target_path(m["folder"], m["filename"]) + ".part"
    except Exception:
        return None


def _rm_part(path: str | None) -> bool:
    """Delete a partial download (retries: Windows may still hold the handle for a moment)."""
    if not path or not path.endswith(".part"):
        return False
    for _ in range(20):
        try:
            if os.path.isfile(path):
                os.remove(path)
            return True
        except OSError:
            time.sleep(0.1)
    return False


def cancel(mid: str, discard: bool = False) -> dict[str, Any]:
    """Stop a download. discard=False → pause (the .part stays, «Скачать» resumes it); discard=True → cancel: stop and
    delete the partial file (also for a paused / failed download with no running job)."""
    with _lock:
        j = _jobs.get(mid)
        running = bool(j and j.get("state") in ("running", "queued", "cancelling"))
        if j and running:
            j["cancel"] = True
            j["discard"] = bool(discard) or bool(j.get("discard"))
            j["state"] = "cancelling"
            return {"ok": True, "job": dict(j)}
    if not discard:
        return {"ok": False, "error": "no job"}
    m = by_id(mid)
    if m and m.get("files"):
        gone = _bundle_discard(m)
        ok = bool(gone["deleted"]) or bool(gone["kept"]) or gone["complete"]
        deleted = gone["deleted"]
    else:
        part = _part_path(mid)
        gone = bool(_rm_part(part))
        ok, deleted = gone, ([os.path.basename(part)] if part and gone else [])
    with _lock:
        j = _jobs.get(mid)
        if j:
            j.update(state="cancelled", downloaded=0, speed=0.0, error=None, finished=time.time())
        return {"ok": ok, "job": dict(j) if j else None, "deleted": deleted}


def pause(mid: str) -> dict[str, Any]:
    return cancel(mid, discard=False)


def start(mid: str) -> dict[str, Any]:
    m = by_id(mid)
    if not m:
        return {"ok": False, "error": "unknown model id"}
    if not m.get("verified") or not m.get("url"):
        return {"ok": False, "error": "URL not verified — download disabled"}
    with _lock:
        cur = _jobs.get(mid)
        if cur and cur.get("state") in ("running", "cancelling", "queued"):
            return {"ok": False, "error": "already running", "job": dict(cur)}
        dest = safe_target_path(m["folder"], m["filename"])
        hit = _bundle_installed(m) if m.get("files") else find_installed(m["folder"], _names_for(m))
        if hit:
            return {"ok": True, "already": True, "path": hit}
        job = {
            "id": mid, "state": "queued", "downloaded": 0, "total": m.get("size_bytes") or 0,
            "error": None, "speed": 0.0, "started": time.time(), "finished": None,
            "dest": dest, "cancel": False, "url": m["url"],
        }
        _jobs[mid] = job
    t = threading.Thread(target=_run_download, args=(mid,), name=f"h3s-dl-{mid}", daemon=True)
    t.start()
    return {"ok": True, "job": _job_snapshot(mid)}


def start_all(include_optional: bool = False) -> dict[str, Any]:
    started, skipped = [], []
    for m in MANIFEST:
        if m.get("optional") and not include_optional:
            skipped.append(m["id"])
            continue
        if (_bundle_installed(m) if m.get("files") else find_installed(m["folder"], _names_for(m))):
            skipped.append(m["id"])
            continue
        r = start(m["id"])
        if r.get("ok") and not r.get("already"):
            started.append(m["id"])
        else:
            skipped.append(m["id"])
    return {"ok": True, "started": started, "skipped": skipped}


def _run_bundle(mid: str, m: dict[str, Any]) -> None:
    """Download each CTranslate2 component with resume. Never expose an incomplete bundle as installed."""
    with _lock:
        job = _jobs[mid]
        job["state"] = "running"
    root = _bundle_root(m)
    os.makedirs(root, exist_ok=True)
    try:
        complete = 0
        for entry in m["files"]:
            target = os.path.join(root, entry["filename"])
            if os.path.isfile(target) and os.path.getsize(target) > 0:
                complete += os.path.getsize(target)
                continue
            part = target + ".part"
            have = os.path.getsize(part) if os.path.isfile(part) else 0
            headers = {"User-Agent": _UA}
            if have:
                headers["Range"] = f"bytes={have}-"
            req = urllib.request.Request(entry["url"], headers=headers)
            with urllib.request.urlopen(req, timeout=60) as resp:
                if have and resp.status == 200:
                    have = 0
                total = 0
                cr = resp.headers.get("Content-Range") or ""
                if "/" in cr:
                    try:
                        total = int(cr.rsplit("/", 1)[-1])
                    except ValueError:
                        pass
                elif resp.headers.get("Content-Length"):
                    total = have + int(resp.headers["Content-Length"])
                with open(part, "ab" if have else "wb") as f:
                    while True:
                        with _lock:
                            stop = bool(job.get("cancel"))
                        if stop:
                            break
                        chunk = resp.read(1024 * 1024)
                        if not chunk:
                            break
                        f.write(chunk)
                        have += len(chunk)
                        with _lock:
                            job["downloaded"] = complete + have
                    if stop:
                        break
                if stop:
                    break
                if total and have != total:
                    raise RuntimeError(f"Неполный файл {entry['filename']}: {have}/{total}")
            if not have:
                raise RuntimeError(f"Пустой файл {entry['filename']}")
            os.replace(part, target)
            complete += have
        with _lock:
            stopped = bool(job.get("cancel"))
            discard = bool(job.get("discard"))
        if stopped:
            if discard:
                _bundle_discard(m)          # .part и уже скачанные компоненты неполного пакета
            with _lock:
                job.update(state="cancelled" if discard else "paused",
                           speed=0.0, finished=time.time())
            return
        if not _bundle_installed(m):
            raise RuntimeError("Whisper: не все компоненты модели скачаны")
        with _lock:
            job.update(state="done", downloaded=complete, total=complete,
                       speed=0.0, finished=time.time(), path=root)
    except Exception as e:
        with _lock:
            job.update(state="error", speed=0.0, error=str(e)[:500], finished=time.time())


def _run_download(mid: str) -> None:
    m = by_id(mid)
    if m and m.get("files"):
        _run_bundle(mid, m)
        return
    with _lock:
        job = _jobs[mid]
        job["state"] = "running"
        dest = job["dest"]
        url = job["url"]
        cancel_flag = lambda: bool(_jobs.get(mid, {}).get("cancel"))  # noqa: E731
    part = dest + ".part"
    expected = (m or {}).get("size_bytes") or 0
    stopped = False
    try:
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        have = os.path.getsize(part) if os.path.isfile(part) else 0
        headers = {"User-Agent": _UA}
        if have > 0:
            headers["Range"] = f"bytes={have}-"
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=60) as resp:
            # If server ignored Range, restart
            if have and resp.status == 200:
                have = 0
            mode = "ab" if have else "wb"
            server_total = 0   # the size the server reports (exact) - 0 = unknown
            cr = resp.headers.get("Content-Range") or ""
            if "/" in cr:
                try:
                    server_total = int(cr.rsplit("/", 1)[-1])
                except ValueError:
                    pass
            elif resp.headers.get("Content-Length") and not have:
                try:
                    server_total = int(resp.headers["Content-Length"])
                except ValueError:
                    pass
            with _lock:
                job["total"] = server_total or expected
                job["downloaded"] = have
            t0 = time.time()
            last_t, last_n = t0, have
            with open(part, mode) as f:
                while True:
                    if cancel_flag():
                        stopped = True
                        break
                    chunk = resp.read(1024 * 1024)
                    if not chunk:
                        break
                    f.write(chunk)
                    have += len(chunk)
                    now = time.time()
                    if now - last_t >= 0.4:
                        speed = (have - last_n) / max(1e-3, now - last_t)
                        last_t, last_n = now, have
                        with _lock:
                            job["downloaded"] = have
                            job["speed"] = round(speed, 1)
                    else:
                        with _lock:
                            job["downloaded"] = have
        if stopped:   # pause keeps the .part (resumable); cancel deletes it
            with _lock:
                discard = bool(job.get("discard"))
            if discard:
                _rm_part(part)
            with _lock:
                job["state"] = "cancelled" if discard else "paused"
                job["speed"] = 0.0
                job["finished"] = time.time()
                if discard:
                    job["downloaded"] = 0
            return
        # finalize: a short file never gets the model's name (a partial model must never be loaded)
        if server_total and have != server_total:
            raise RuntimeError(f"incomplete download: {have} of {server_total} bytes (the .part is kept - «Скачать» resumes it)")
        if not server_total and expected and have < expected * (1 - _SIZE_TOL):
            raise RuntimeError(f"incomplete download: {have} < {expected}")
        os.replace(part, dest)
        with _lock:
            job["downloaded"] = have
            job["state"] = "done"
            job["finished"] = time.time()
            job["path"] = dest
    except Exception as e:
        with _lock:
            job = _jobs.get(mid) or {}
            if job.get("state") not in ("cancelled", "paused"):
                job["state"] = "error"
                job["error"] = str(e)[:500]
                job["finished"] = time.time()


# ---------------------------------------------------------------- welcome / ui prefs

def ui_prefs_get() -> dict[str, Any]:
    from . import h3s_library as lib
    raw = lib._read_json(lib.settings_path(), {})  # noqa: SLF001 — shared settings file
    ui = raw.get("ui") if isinstance(raw.get("ui"), dict) else {}
    return {"welcome_dismissed": bool(ui.get("welcome_dismissed"))}


def ui_prefs_set(patch: dict[str, Any]) -> dict[str, Any]:
    from . import h3s_library as lib
    path = lib.settings_path()
    raw = lib._read_json(path, {})  # noqa: SLF001
    ui = dict(raw.get("ui") or {}) if isinstance(raw.get("ui"), dict) else {}
    if "welcome_dismissed" in patch:
        ui["welcome_dismissed"] = bool(patch["welcome_dismissed"])
    raw["ui"] = ui
    raw.setdefault("v", 1)
    lib._write_json(path, raw)  # noqa: SLF001
    return ui_prefs_get()


def required_missing_count() -> int:
    return status_scan()["counts"]["required_missing"]


# ---------------------------------------------------------------- file actions (reveal / remove)

def _open_in_file_manager(path: str) -> None:
    """Show a file (selected) or a folder in the OS file manager — the user clicked the button."""
    import subprocess
    import sys
    p = os.path.normpath(path)
    if os.name == "nt":
        if os.path.isfile(p):
            subprocess.Popen(["explorer", "/select,", p])
        else:
            os.startfile(p)  # noqa: S606
    elif sys.platform == "darwin":
        subprocess.Popen(["open", "-R", p] if os.path.isfile(p) else ["open", p])
    else:
        subprocess.Popen(["xdg-open", os.path.dirname(p) if os.path.isfile(p) else p])


def reveal(mid: str = "") -> dict[str, Any]:
    """Open the installed file, or the folder the download would go to, or the models root."""
    if mid:
        m = by_id(mid)
        if not m:
            raise ValueError("Неизвестная модель")
        found = _bundle_installed(m) if m.get("files") else find_installed(m["folder"], _names_for(m))
        if found:
            target = found
        else:
            roots = _folder_roots(m["folder"])
            if not roots:
                raise ValueError(f"Папка «{m['folder']}» не зарегистрирована в ComfyUI")
            if not os.path.isdir(roots[0]):
                os.makedirs(roots[0], exist_ok=True)
            target = roots[0]
    else:
        import folder_paths
        target = os.path.abspath(folder_paths.models_dir)
    if not target or not os.path.exists(target):
        raise ValueError("Файл или папка не найдены")
    _open_in_file_manager(target)
    return {"path": target}


def remove(mid: str) -> dict[str, Any]:
    """Delete the installed file (or the partial one) of a manifest entry. Only files that match the
    manifest's own names inside the registered model folders are touched."""
    m = by_id(mid)
    if not m:
        raise ValueError("Неизвестная модель")
    job = _jobs.get(mid)
    if job and job.get("state") in ("running", "queued", "cancelling"):
        raise RuntimeError("Сначала остановите загрузку")
    removed = []
    found = _bundle_installed(m) if m.get("files") else find_installed(m["folder"], _names_for(m))
    if m.get("files"):
        root = _bundle_root(m)
        for f in m["files"]:
            for path in (os.path.join(root, f["filename"]),
                         os.path.join(root, f["filename"] + ".part")):
                if os.path.isfile(path):
                    os.remove(path)
                    removed.append(path)
        if os.path.isdir(root) and not os.listdir(root):
            os.rmdir(root)
    elif found and os.path.isfile(found):
        os.remove(found)
        removed.append(found)
    try:
        part = safe_target_path(m["folder"], m["filename"]) + ".part"
        if not m.get("files") and os.path.isfile(part):
            os.remove(part)
            removed.append(part)
    except Exception:
        pass
    if not removed:
        raise ValueError("Файл не найден")
    with _lock:
        _jobs.pop(mid, None)
    return {"removed": removed, "freed": sum(1 for _ in removed), "scan": status_scan()}
