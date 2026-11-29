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
                'url': 'https://huggingface.co/Systran/faster-whisper-tiny/resolve/main/tokenizer.json'},
               {'filename': 'vocabulary.txt',
                'url': 'https://huggingface.co/Systran/faster-whisper-tiny/resolve/main/vocabulary.txt'}],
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
                'url': 'https://huggingface.co/Systran/faster-whisper-base/resolve/main/tokenizer.json'},
               {'filename': 'vocabulary.txt',
                'url': 'https://huggingface.co/Systran/faster-whisper-base/resolve/main/vocabulary.txt'}],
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
                'url': 'https://huggingface.co/Systran/faster-whisper-small/resolve/main/tokenizer.json'},
               {'filename': 'vocabulary.txt',
                'url': 'https://huggingface.co/Systran/faster-whisper-small/resolve/main/vocabulary.txt'}],
     'size_bytes': 486000000,
     'size_label': '~486 MB',
     'optional': True,
     'verified': True,
     'alternatives': []}
]

# User-selected additions; immutable Hugging Face revisions and LFS checksums.
MANIFEST.extend([{'id': 'ref2va_pruned_int8',
  'group': 'gen',
  'label': 'MiniMax H3 Ref2VA Pruned INT8',
  'folder': 'diffusion_models',
  'filename': 'minimax_h3_ref2va_pruned_int8_convrot.safetensors',
  'url': 'https://huggingface.co/Comfy-Org/MiniMax-H3/resolve/4b53a35191437de05370da548e59aeabe2a5a09a/diffusion_models/minimax_h3_ref2va_pruned_int8_convrot.safetensors',
  'size_bytes': 20970379616,
  'size_label': '20.97 GB',
  'sha256': '9255f52b6677845ad238f20dfaafa94727053694127ab7f255c048f0f9365779',
  'optional': True,
  'verified': True,
  'alternatives': [],
  'note': 'Ref2VA; pruned architecture; pi-H3 candidate.'},
 {'id': 'eros_orthfix_hq',
  'group': 'gen',
  'label': 'TenEros Max Ref2VA OrthFix HQ',
  'folder': 'diffusion_models',
  'filename': '10Eros_Max_8stepTurbo_v1.0_ref2va_orthfix_activation_learned_HQ.safetensors',
  'url': 'https://huggingface.co/LokkenJP/TenEros_Max_optimized_learned/resolve/7828c193d81834f1a4b8a93f927af5c2f94c7706/10Eros_Max_8stepTurbo_v1.0_ref2va_orthfix_activation_learned_HQ.safetensors',
  'size_bytes': 17921431598,
  'size_label': '17.92 GB',
  'sha256': 'ae7df01a3815df1feee23f4f3c70f786d3c0b564f12bf8a7d109831a38ca5fc8',
  'optional': True,
  'verified': True,
  'alternatives': [],
  'note': '8-step turbo; author requires ComfyUI 0.44.0 or newer; do not assume pi compatibility.'},
 {'id': 'qwen_int8',
  'group': 'gen',
  'label': 'Qwen3VL 32B INT8 ConvRot',
  'folder': 'text_encoders',
  'filename': 'qwen3vl_32b_minimax_h3_int8_convrot.safetensors',
  'url': 'https://huggingface.co/Comfy-Org/MiniMax-H3/resolve/4b53a35191437de05370da548e59aeabe2a5a09a/text_encoders/qwen3vl_32b_minimax_h3_int8_convrot.safetensors',
  'size_bytes': 27141342152,
  'size_label': '27.14 GB',
  'sha256': 'bc2ced0fbea64757fa9acddccfc0b3f4819d1dcf1da6c124d690d368be283923',
  'optional': True,
  'verified': True,
  'alternatives': [],
  'note': 'MiniMax H3 text encoder; CPU offload may be needed on 24 GB VRAM.'},
 {'id': 'vae_video_fp16',
  'group': 'gen',
  'label': 'MiniMax H3 Video VAE FP16',
  'folder': 'vae',
  'filename': 'minimax_h3_video_vae_fp16.safetensors',
  'url': 'https://huggingface.co/Comfy-Org/MiniMax-H3/resolve/4b53a35191437de05370da548e59aeabe2a5a09a/vae/minimax_h3_video_vae_fp16.safetensors',
  'size_bytes': 5207808496,
  'size_label': '5.21 GB',
  'sha256': '7c1f131492e7eddacaac9069a61b81bdd39de5cc96561e677c5eab1cdce5e522',
  'optional': True,
  'verified': True,
  'alternatives': [],
  'note': 'Alternative video decoder.'},
 {'id': 'vae_sol_int8',
  'group': 'gen',
  'label': 'SOL VAE INT8 ConvRot',
  'folder': 'vae',
  'filename': 'minimax_h3_sol_vae_int8_convrot.safetensors',
  'url': 'https://huggingface.co/Comfy-Org/MiniMax-H3/resolve/4b53a35191437de05370da548e59aeabe2a5a09a/vae/minimax_h3_sol_vae_int8_convrot.safetensors',
  'size_bytes': 1988306504,
  'size_label': '1.99 GB',
  'sha256': 'a742069ba173bc3aba64cf8d8289d073e0818f2753f2fc2768f0342645089682',
  'optional': True,
  'verified': True,
  'alternatives': [],
  'note': 'Specialized SOL decoder; not an automatic replacement for standard video VAE.'},
 {'id': 'veda_r2va_fp8',
  'group': 'accel',
  'label': 'VEDA R2VA Predictor FP8',
  'folder': 'veda',
  'filename': 'minimax_h3_r2va_veda_preview_fp8.safetensors',
  'url': 'https://huggingface.co/Veda-Sparse/Minimax-H3-R2VA-Veda-Preview/resolve/1598b407905b7c0af85aa0c13acdfa6f01ff2982/minimax_h3_r2va_veda_preview_fp8.safetensors',
  'size_bytes': 275415752,
  'size_label': '0.28 GB',
  'sha256': '23edace948693772be33d5cc945d302d2b037a29bd44bd57071bfbdd8b02517d',
  'optional': True,
  'verified': True,
  'alternatives': [],
  'note': 'Requires VEDA Sparse Attention; Ref2VA.'},
 {'id': 'pi_dwd_2',
  'group': 'accel',
  'label': 'pi-H3 DWD Adapter 2-step INT8',
  'folder': 'loras',
  'filename': 'pi_h3_2step_dwd_adapter_int8_convrot.safetensors',
  'url': 'https://huggingface.co/Lakonik/pi-H3/resolve/4a864589b0fac3d14768f932c930c4dcf1a17b56/pi_h3_2step_dwd_adapter_int8_convrot.safetensors',
  'size_bytes': 2192176240,
  'size_label': '2.19 GB',
  'sha256': 'ef98527409eee4eaec8183265f4ee22d265680524237fae7149dbc203e11e739',
  'optional': True,
  'verified': True,
  'alternatives': [],
  'note': 'Only compatible pruned H3 models; matching pi step setting required.'},
 {'id': 'pi_dwd_4',
  'group': 'accel',
  'label': 'pi-H3 DWD Adapter 4-step INT8',
  'folder': 'loras',
  'filename': 'pi_h3_4step_dwd_adapter_int8_convrot.safetensors',
  'url': 'https://huggingface.co/Lakonik/pi-H3/resolve/4a864589b0fac3d14768f932c930c4dcf1a17b56/pi_h3_4step_dwd_adapter_int8_convrot.safetensors',
  'size_bytes': 2192176240,
  'size_label': '2.19 GB',
  'sha256': 'a2fa1caae2cd4a12f85cc3eccd2a360fe9dabf430623d47deca619605e96ee6d',
  'optional': True,
  'verified': True,
  'alternatives': [],
  'note': 'Only compatible pruned H3 models; matching pi step setting required.'},
 {'id': 'sam31',
  'group': 'face',
  'label': 'SAM 3.1 Multiplex FP16',
  'folder': 'checkpoints',
  'filename': 'sam3.1_multiplex_fp16.safetensors',
  'url': 'https://huggingface.co/Comfy-Org/sam3.1/resolve/7bb8374780a725b4353ed31f3a9395c9742b5621/checkpoints/sam3.1_multiplex_fp16.safetensors',
  'size_bytes': 1745546848,
  'size_label': '1.75 GB',
  'sha256': '9ba99c92703c2e8b4f47de2d34a539bb8e18923049e238b780d70dbe6368eb03',
  'optional': True,
  'verified': True,
  'alternatives': [],
  'note': 'Requires native ComfyUI SAM3 tracking nodes.'},
 {'id': 'whisper_medium',
  'group': 'speech',
  'label': 'Faster Whisper medium',
  'folder': 'whisper',
  'filename': 'faster-whisper-medium',
  'url': 'https://huggingface.co/Systran/faster-whisper-medium/resolve/08e178d48790749d25932bbc082711ddcfdfbc4f/model.bin',
  'files': [{'filename': 'config.json',
             'url': 'https://huggingface.co/Systran/faster-whisper-medium/resolve/08e178d48790749d25932bbc082711ddcfdfbc4f/config.json',
             'size_bytes': 2257,
             'sha256': None},
            {'filename': 'model.bin',
             'url': 'https://huggingface.co/Systran/faster-whisper-medium/resolve/08e178d48790749d25932bbc082711ddcfdfbc4f/model.bin',
             'size_bytes': 1527906378,
             'sha256': '9b45e1009dcc4ab601eff815b61d80e60ce3fd8c74c1a14f4a282258286b51ae'},
            {'filename': 'tokenizer.json',
             'url': 'https://huggingface.co/Systran/faster-whisper-medium/resolve/08e178d48790749d25932bbc082711ddcfdfbc4f/tokenizer.json',
             'size_bytes': 2203239,
             'sha256': None},
            {'filename': 'vocabulary.txt',
             'url': 'https://huggingface.co/Systran/faster-whisper-medium/resolve/08e178d48790749d25932bbc082711ddcfdfbc4f/vocabulary.txt',
             'size_bytes': 459861,
             'sha256': None}],
  'size_bytes': 1530571735,
  'size_label': '1.53 GB',
  'optional': True,
  'verified': True,
  'alternatives': [],
  'note': 'CPU CTranslate2; local only.'},
 {'id': 'whisper_large_v3',
  'group': 'speech',
  'label': 'Faster Whisper large-v3',
  'folder': 'whisper',
  'filename': 'faster-whisper-large-v3',
  'url': 'https://huggingface.co/Systran/faster-whisper-large-v3/resolve/edaa852ec7e145841d8ffdb056a99866b5f0a478/model.bin',
  'files': [{'filename': 'config.json',
             'url': 'https://huggingface.co/Systran/faster-whisper-large-v3/resolve/edaa852ec7e145841d8ffdb056a99866b5f0a478/config.json',
             'size_bytes': 2394,
             'sha256': None},
            {'filename': 'model.bin',
             'url': 'https://huggingface.co/Systran/faster-whisper-large-v3/resolve/edaa852ec7e145841d8ffdb056a99866b5f0a478/model.bin',
             'size_bytes': 3087284237,
             'sha256': '69f74147e3334731bc3a76048724833325d2ec74642fb52620eda87352e3d4f1'},
            {'filename': 'preprocessor_config.json',
             'url': 'https://huggingface.co/Systran/faster-whisper-large-v3/resolve/edaa852ec7e145841d8ffdb056a99866b5f0a478/preprocessor_config.json',
             'size_bytes': 340,
             'sha256': None},
            {'filename': 'tokenizer.json',
             'url': 'https://huggingface.co/Systran/faster-whisper-large-v3/resolve/edaa852ec7e145841d8ffdb056a99866b5f0a478/tokenizer.json',
             'size_bytes': 2480617,
             'sha256': None},
            {'filename': 'vocabulary.json',
             'url': 'https://huggingface.co/Systran/faster-whisper-large-v3/resolve/edaa852ec7e145841d8ffdb056a99866b5f0a478/vocabulary.json',
             'size_bytes': 1068114,
             'sha256': None}],
  'size_bytes': 3090835702,
  'size_label': '3.09 GB',
  'optional': True,
  'verified': True,
  'alternatives': [],
  'note': 'CPU CTranslate2; local only.'},
 {'id': 'whisper_large_v3_turbo',
  'group': 'speech',
  'label': 'Faster Whisper large-v3-turbo',
  'folder': 'whisper',
  'filename': 'faster-whisper-large-v3-turbo',
  'url': 'https://huggingface.co/mobiuslabsgmbh/faster-whisper-large-v3-turbo/resolve/0a363e9161cbc7ed1431c9597a8ceaf0c4f78fcf/model.bin',
  'files': [{'filename': 'config.json',
             'url': 'https://huggingface.co/mobiuslabsgmbh/faster-whisper-large-v3-turbo/resolve/0a363e9161cbc7ed1431c9597a8ceaf0c4f78fcf/config.json',
             'size_bytes': 2263,
             'sha256': None},
            {'filename': 'model.bin',
             'url': 'https://huggingface.co/mobiuslabsgmbh/faster-whisper-large-v3-turbo/resolve/0a363e9161cbc7ed1431c9597a8ceaf0c4f78fcf/model.bin',
             'size_bytes': 1617884929,
             'sha256': 'e76620f83d5f5b69efd3d87e3dc180c1bd21df9fbebacfd4335e5e1efcc018da'},
            {'filename': 'preprocessor_config.json',
             'url': 'https://huggingface.co/mobiuslabsgmbh/faster-whisper-large-v3-turbo/resolve/0a363e9161cbc7ed1431c9597a8ceaf0c4f78fcf/preprocessor_config.json',
             'size_bytes': 340,
             'sha256': None},
            {'filename': 'tokenizer.json',
             'url': 'https://huggingface.co/mobiuslabsgmbh/faster-whisper-large-v3-turbo/resolve/0a363e9161cbc7ed1431c9597a8ceaf0c4f78fcf/tokenizer.json',
             'size_bytes': 2710337,
             'sha256': None},
            {'filename': 'vocabulary.json',
             'url': 'https://huggingface.co/mobiuslabsgmbh/faster-whisper-large-v3-turbo/resolve/0a363e9161cbc7ed1431c9597a8ceaf0c4f78fcf/vocabulary.json',
             'size_bytes': 1068114,
             'sha256': None}],
  'size_bytes': 1621665983,
  'size_label': '1.62 GB',
  'optional': True,
  'verified': True,
  'alternatives': [],
  'note': 'CPU CTranslate2; local only.'},
 {'id': 'veda_mt_vae',
  'group': 'accel',
  'label': 'VEDA MT Video VAE INT8 ConvRot',
  'folder': 'veda',
  'filename': 'minimax_h3_mt_video_vae_int8_convrot.safetensors',
  'url': None,
  'size_bytes': None,
  'size_label': 'Unknown',
  'optional': True,
  'verified': False,
  'alternatives': [],
  'note': 'Source not verified; local detection only. Decoder integration not confirmed.'},
 {'id': 'person_yolo',
  'group': 'face',
  'label': 'Person YOLOv8m Segmentation',
  'folder': 'ultralytics',
  'filename': 'person_yolov8m-seg.pt',
  'url': None,
  'size_bytes': None,
  'size_label': 'Unknown',
  'optional': True,
  'verified': False,
  'alternatives': [],
  'note': 'Source not verified; local detection only. Swap expects ultralytics/segm/person_yolov8m-seg.pt.'},
 {'id': 'swap_ref11',
  'group': 'face',
  'label': 'Character Swap v1.1 Ref2VA',
  'folder': 'loras',
  'filename': 'minimax_h3_character_swap_v1.1_ref2va_fro.safetensors',
  'url': None,
  'size_bytes': None,
  'size_label': 'Unknown',
  'optional': True,
  'verified': False,
  'alternatives': [],
  'note': 'Source not verified; local detection only.'}])

for _m in MANIFEST:
    if _m["id"] in {"lora_turbo","latent_upscaler","relay_x2","relay_vae_x2","taeh3"}:
        _m["optional"] = True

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
    """Registered model directories plus the standard local folder, in priority order."""
    try:
        import folder_paths
        aliases = {"diffusion_models": ("diffusion_models", "unet"),
                   "text_encoders": ("text_encoders", "clip"),
                   "veda": ("veda",), "ultralytics": ("ultralytics", "ultralytics_segm")}
        base = os.path.abspath(folder_paths.models_dir)
        roots = []
        for key in aliases.get(kind, (kind,)):
            try:
                roots.extend(folder_paths.get_folder_paths(key) or [])
            except Exception:
                pass
        candidate = os.path.join(base, kind)
        if not roots:
            try:
                folder_paths.add_model_folder_path(kind, candidate)
            except Exception:
                pass
        roots.append(candidate)
        for key in aliases.get(kind, (kind,)):
            alternate = os.path.join(base, key)
            if os.path.isdir(alternate):
                roots.append(alternate)
        result, seen = [], set()
        for root in roots:
            if not root:
                continue
            root = os.path.abspath(root)
            identity = os.path.normcase(os.path.realpath(root))
            if identity not in seen:
                seen.add(identity)
                result.append(root)
        return result
    except Exception:
        return []


def _search_roots(kind):
    """Find misplaced files in other configured model roots too; never change download destination."""
    roots = list(_folder_roots(kind))
    try:
        import folder_paths
        base = os.path.abspath(folder_paths.models_dir)
        roots.append(base)
        for key, value in getattr(folder_paths, "folder_names_and_paths", {}).items():
            if key in ("custom_nodes", "configs"):
                continue
            for root in value[0]:
                if root:
                    roots.append(os.path.abspath(root))
    except Exception:
        pass
    seen = set()
    for root in roots:
        key = os.path.normcase(os.path.realpath(root))
        if key not in seen and os.path.isdir(root):
            seen.add(key)
            yield root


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


def find_installed(folder: str, names, expected: int | None = None, *, broad=False) -> str | None:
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
    for root in (_search_roots(folder) if broad else _folder_roots(folder)):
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
    """Complete packages in any configured Whisper root, including nested directories."""
    for root in _folder_roots(m["folder"]):
        direct = os.path.join(root, m["filename"])
        if _bundle_at(direct, m):
            return direct
        if not os.path.isdir(root):
            continue
        for directory, dirs, _ in os.walk(root):
            for name in dirs:
                if name.lower() == m["filename"].lower():
                    candidate = os.path.join(directory, name)
                    if _bundle_at(candidate, m):
                        return candidate
    return None


def _bundle_partial(m: dict[str, Any]) -> dict[str, Any] | None:
    root = _bundle_root(m)
    paths = [os.path.join(root, f["filename"]) for f in m["files"]]
    part_bytes = sum(os.path.getsize(p) for path in paths for p in (path, path + ".part")
                     if os.path.isfile(p))
    return {"bytes": part_bytes, "path": root} if part_bytes else None


def _bundle_discard(m: dict[str, Any]) -> dict[str, Any]:
    """Cancel removes partial files, never pre-existing completed components."""
    root = _bundle_root(m)
    complete = _bundle_at(root, m)
    job = _jobs.get(m["id"]) or {}
    owned = set(job.get("created_files", []))
    deleted, kept = [], []
    for f in m["files"]:
        name = f["filename"]
        path = os.path.join(root, name)
        part = path + ".part"
        if os.path.isfile(part) and _rm_part(part):
            deleted.append(os.path.basename(part))
        if os.path.isfile(path):
            if not complete and name in owned and not os.path.islink(path):
                removed = False
                for _ in range(20):
                    try:
                        os.remove(path)
                        removed = True
                        break
                    except FileNotFoundError:
                        removed = True
                        break
                    except OSError:
                        time.sleep(0.1)
                (deleted if removed else kept).append(name)
            else:
                kept.append(name)
    if not complete:
        try:
            os.rmdir(root)
        except OSError:
            pass
    return {"deleted": deleted, "kept": kept, "complete": complete}


def dependency_status():
    """Read-only diagnostics. No imports of optional GPU libraries and no installs."""
    import importlib.metadata as metadata
    import sys
    rows = []
    for name, purpose, required in (
        ("torch", "H3 inference", True), ("numpy", "Frame processing", True),
        ("Pillow", "Images", True), ("av", "Media I/O", True),
        ("aiohttp", "ComfyUI API", True), ("safetensors", "Model weights", True),
        ("imageio-ffmpeg", "Streaming export", False), ("psutil", "RAM monitoring", False),
        ("faster-whisper", "Lyrics and vocal pauses", False), ("ctranslate2", "Whisper CPU", False),
        ("ultralytics", "Person segmentation", False), ("opencv-python", "Face and mask processing", False),
        ("sageattention", "Optional attention", False), ("triton-windows", "Optional Windows kernels", False)):
        try:
            version = metadata.version(name)
        except metadata.PackageNotFoundError:
            if name == "opencv-python":
                try:
                    version = metadata.version("opencv-python-headless")
                except metadata.PackageNotFoundError:
                    version = None
            else:
                version = None
        rows.append(dict(name=name, purpose=purpose, required=required, version=version,
                         status="installed" if version else "missing",
                         url="https://pypi.org/project/" + name + "/"))
    try:
        import nodes
        registered = getattr(nodes, "NODE_CLASS_MAPPINGS", {}) or {}
    except Exception:
        registered = {}
    root = os.path.dirname(os.path.abspath(__file__))
    for name, folder, classes, url in (
        ("VEDA Sparse Attention", "veda-sparse-attention", (), None),
        ("Spark-H3", "Spark-H3", (), None),
        ("OreX / RelayVSR", "comfyui-OreX", ("RelayVSRAutoChunked",), "https://github.com/orex2121/comfyui-OreX"),
        ("KandinskySR", "KandinskySR", (), "https://github.com/PedroMarinhoDev/ComfyUI-KandinskySR"),
        ("H3 Latent Upscaler", "Comfyui_Minimax_h3_latent_Upscaler", (), "https://github.com/LBH-123-AI/Comfyui_Minimax_h3_latent_Upscaler")):
        present = os.path.isdir(os.path.join(os.path.dirname(root), folder))
        ready = bool(classes) and all(c in registered for c in classes)
        rows.append(dict(name=name, purpose="Optional custom nodes", required=False,
                         status="registered" if ready else "directory found" if present else "not detected",
                         url=url, version=None))
    try:
        import importlib.util
        sam = importlib.util.find_spec("comfy_extras.nodes_sam3") is not None
    except Exception:
        sam = False
    rows.append(dict(name="Native SAM3", purpose="SAM 3.1 Swap", required=False,
                     status="module found" if sam else "not detected",
                     url="https://github.com/comfyanonymous/ComfyUI", version=None))
    return rows


def _model_index():
    index = {}
    for root in _search_roots("diffusion_models"):
        for directory, _, files in os.walk(root):
            for name in files:
                if not name.endswith((".part", ".tmp")):
                    index.setdefault(name.lower(), []).append(os.path.join(directory, name))
    return index


def _bundle_at(root, m):
    try:
        return all(os.path.isfile(os.path.join(root, f["filename"]))
                   and os.path.getsize(os.path.join(root, f["filename"])) > 0
                   and (not f.get("size_bytes") or os.path.getsize(os.path.join(root, f["filename"])) == f["size_bytes"])
                   for f in m["files"])
    except OSError:
        return False


def status_scan(items: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """Installed/missing (+ partial .part) for each manifest entry."""
    out = []
    installed = 0
    required_missing = 0
    index = None
    for m in (items or MANIFEST):
        names = _names_for(m)
        path = _bundle_installed(m) if m.get("files") else find_installed(m["folder"], names)
        external = False
        if not path:
            if index is None:
                index = _model_index()
            if m.get("files"):
                for candidate in index.get("model.bin", []):
                    folder = os.path.dirname(candidate)
                    if os.path.basename(folder).lower() == m["filename"].lower() and _bundle_at(folder, m):
                        path = folder
                        break
            else:
                path = next((p for n in names for p in index.get(n.lower(), [])), None)
            external = bool(path)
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
        st = "external" if external else ("installed" if path else ("partial" if part else "missing"))
        if path and not external:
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
            "sha256": m.get("sha256"),
            "status": st,
            "path": path,
            "external": external,
            "found_name": found_name,
            "found_alt": alt,
            "partial": part,
            "job": {k: job[k] for k in ("state", "downloaded", "total", "error", "speed", "started", "finished") if job and k in job} if job else None,
        })
    return {
        "groups": [{"id": gid, "label": lab} for gid, lab in GROUPS],
        "dependencies": dependency_status(),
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
            "created_files": list((cur or {}).get("created_files", [])),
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


def _verify_download(path, entry):
    expected = entry.get("size_bytes")
    digest = entry.get("sha256")
    if expected and os.path.getsize(path) != expected:
        raise RuntimeError("Exact file size mismatch: " + os.path.basename(path))
    if digest:
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for block in iter(lambda: f.read(8 * 1024 * 1024), b""):
                h.update(block)
        if h.hexdigest().lower() != digest.lower():
            raise RuntimeError("SHA-256 mismatch; discard the partial file and retry")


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
                _verify_download(target, entry)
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
            _verify_download(part, entry)
            os.replace(part, target)
            with _lock:
                job.setdefault("created_files", []).append(entry["filename"])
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
        if m and m.get("sha256"):
            _verify_download(part, m)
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
        root = found or _bundle_root(m)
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
