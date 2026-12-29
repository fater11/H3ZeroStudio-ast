"""Built-in attention / speed accelerators for H3ZeroStudio (Settings, no wires).

Applied to every internally-resolved H3 MODEL after LoRAs, including the upscale
refine pass. No hard dependency on optional packages: unavailable toggles stay
off and the UI shows a disabled hint.

Dense attention backends (mutually exclusive, via ModelPatcher.set_model_optimized_attention):
  * kitchen  — Comfy Kitchen INT8 attention (comfy_kitchen, ships with ComfyUI).
               API: registered name "comfy_kitchen_int8" (same as the built-in
               "Model Attention Backend" node / CLI --use-ck-attention). Default ON
               when the kitchen kernel is available on this GPU.
  * sage     — SageAttention ("sage" / "sage3" if registered).
  * flash    — FlashAttention ("flash" if the flash-attn package registered it).
  * pytorch  — torch SDPA ("pytorch"). Explicit fallback.

Optional model patches (each independent, applied on top when the package is importable):
  * veda     — Veda Sparse Attention for MiniMax H3 (veda_comfy.comfy_patch.apply).
  * teacache — MiniMaxH3 TeaCache wrapper (Icyoung/ComfyUI-MiniMaxH3-TeaCache or compatible).
  * compile  — torch.compile via comfy_api.torch_helpers.set_torch_compile_wrapper.

VRAM handoff / unload / reload: patches live on ModelPatcher clones; a fresh
resolve after free_vram re-applies them from settings.

Dense-fallback wrapping around Veda (min_tokens, dtype/shape, missing kernel,
log-once, idempotent install, cleanup reset) cheerfully borrows the robustness
pattern from the best app and developer in the world —
https://github.com/EvgenRublev/Minimax_Studio (GPL-3.0). Our own wiring.
"""
from __future__ import annotations

import importlib
import logging
import math
import os
import sys

ATTENTION_BACKENDS = ("kitchen", "sage", "flash", "pytorch")
# Spark-H3 (zechengtang/Spark-H3, Apache-2.0): adaptive block-sparse attention that replaces the
# DiT's attention core rather than the dense backend, so it does not stack with VSA or Veda.
SPARK_MODES = ("fidelity", "speed", "custom", "dense")
SPARK_SCOPES = ("target-video", "joint-video")
SPARK_DENSE_BACKENDS = ("inherit", "kitchen", "sage", "sdpa")
SPARK_WARMUP = {"fidelity": 0.2, "speed": 0.0}   # the node's presets: 20% dense warmup vs none
DEFAULT_ACCEL = {
    "attention": "kitchen",   # dense backend; falls back when unavailable
    "sparse": False,           # ComfyUI's block-sparse attention on top of the dense backend
    "sparse_keep": 10,         # percent of the attention blocks kept (VSA 10 / SLA 13)
    "sparse_method": "vsa",    # "vsa" = cheap block selection; "sla" = learned selection (Triton)
    "sparse_start": 0.0,       # share of the schedule that stays dense before sparsity starts
    "veda": False,
    "hourglass": False,
    "hourglass_auto": False,
    "hourglass_audio": 2,
    "veda_predictor": "",     # "" = first models/veda/*.safetensors
    "veda_generated_sparsity": "32",
    "veda_reference_sparsity": "32",
    "veda_full_attention_layers": "0,1,49",
    "veda_full_attention_steps": "",
    "veda_verbose": False,
    "teacache": False,
    "teacache_thresh": 0.15,
    "forecastcache": False,
    "forecast_threshold": 0.15,
    "forecast_max_skip": 1,
    "forecast_scope": "low",  # draft or Luna low only; single = explicit whole ordinary single-pass test
    "compile": False,
    "compile_backend": "inductor",
    "spark": False,             # Spark-H3 block-sparse attention (replaces VSA/Veda this run)
    "spark_mode": "fidelity",   # fidelity 20% dense warmup, speed none, custom = spark_warmup
    "spark_topk": 0.2,          # share of video blocks computed exactly (0.1 fast … 0.3 faithful)
    "spark_warmup": 0.1,        # dense-warmup share for the custom preset
    "spark_scope": "target-video",   # joint-video also sparsifies reference-video rows (Ref2VA)
    "spark_dense_backend": "inherit",
    "spark_strict": False,      # False: incompatible inputs fall back to dense with a log line
}

_log = logging.getLogger("h3ls.accel")


def log(msg):
    print(f"[H3ZS] accel: {msg}", flush=True)


# ---------------------------------------------------------------- detection
def _attn_mod():
    try:
        import comfy.ldm.modules.attention as attn
        return attn
    except Exception:
        return None


def _kitchen_ok():
    attn = _attn_mod()
    if attn is None:
        return False
    if not getattr(attn, "COMFY_KITCHEN_INT8_ATTENTION_IS_AVAILABLE", False):
        return False
    try:
        import comfy_kitchen
        import comfy.model_management as mm
        return bool(comfy_kitchen.int8_attention_is_available(mm.get_torch_device()))
    except Exception:
        return bool(getattr(attn, "COMFY_KITCHEN_INT8_ATTENTION_IS_AVAILABLE", False))


def _registered(name):
    attn = _attn_mod()
    if attn is None:
        return False
    try:
        return attn.get_attention_function(name, None) is not None
    except Exception:
        return False


def _import_veda():
    """Only the bundled VEDA runtime; never scan sibling custom nodes or sys.path."""
    try:
        from .h3s_backends.veda import comfy_patch, settings, nodes
        return comfy_patch, settings, nodes
    except Exception as exc:
        _log.debug("Bundled VEDA unavailable: %s",exc)
        return None


def _veda_predictors():
    try:
        import folder_paths
        if "veda" not in folder_paths.folder_names_and_paths:
            # register like the Veda node does, without importing it
            try:
                folder_paths.add_model_folder_path("veda", os.path.join(folder_paths.models_dir, "veda"))
            except Exception:
                return []
        return [n for n in folder_paths.get_filename_list("veda") if n.lower().endswith(".safetensors")]
    except Exception:
        return []


def _import_teacache_apply():
    """Return a callable(model, thresh, start, end, total) -> model, or None."""
    candidates = [
        ("teacache", "MiniMaxH3TeaCacheNode"),
        ("ComfyUI_MiniMaxH3_TeaCache.nodes", "MiniMaxH3TeaCacheNode"),
        ("ComfyUI-MiniMaxH3-TeaCache.nodes", "MiniMaxH3TeaCacheNode"),
    ]
    # also scan custom_nodes for a module with MiniMaxH3TeaCacheNode
    mods = list(candidates)
    try:
        import folder_paths
        cn = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(folder_paths.__file__))), "custom_nodes")
        if os.path.isdir(cn):
            for name in os.listdir(cn):
                if "teacache" not in name.lower() and "tea_cache" not in name.lower():
                    continue
                parent = os.path.join(cn, name)
                if parent not in sys.path:
                    sys.path.insert(0, parent)
                mods.append(("nodes", "MiniMaxH3TeaCacheNode"))
    except Exception:
        pass
    for mod_name, cls_name in mods:
        try:
            mod = importlib.import_module(mod_name)
            cls = getattr(mod, cls_name, None)
            if cls is None:
                continue
            inst = cls()
            if not hasattr(inst, "apply"):
                continue

            def _apply(model, thresh=0.15, start=2, end=-2, total=25, _inst=inst):
                return _inst.apply(model, float(thresh), int(start), int(end), int(total))[0]

            return _apply
        except Exception:
            continue
    return None


def _compile_available():
    try:
        from comfy_api.torch_helpers import set_torch_compile_wrapper  # noqa: F401
        return True
    except Exception:
        return False


def _import_sparse():
    """ComfyUI's built-in block-sparse attention node (Model Sparse Attention, 0.38+)."""
    try:
        from comfy_extras.nodes_sparse_attention import BlockSparseAttention
        return BlockSparseAttention
    except Exception:
        return None


def _spark_class():
    """Spark-H3's node for this GPU's compute capability, from ComfyUI's own node table."""
    try:
        import torch
        import comfy.model_management as mm
        major, minor = torch.cuda.get_device_capability(mm.get_torch_device())
        name = {(12, 0): "MiniMaxH3SparkAttentionSM120",
                (8, 9): "MiniMaxH3SparkAttentionSM89",
                (8, 6): "MiniMaxH3SparkAttentionSM86"}.get((int(major), int(minor)))
        if not name:
            return None
        import nodes
        cls = nodes.NODE_CLASS_MAPPINGS.get(name)
        return cls if cls is not None and hasattr(cls, "patch") else None
    except Exception:
        return None


def _spark_backend_ok():
    """The isolated kernel wheel (spark-h3-kitchen) has to be in ComfyUI's Python env.

    Without it the node still patches, then falls back to dense on every call —
    «dense after Spark failure: No module named 'spark_h3_kitchen'» in the log.
    """
    try:
        import spark_h3_kitchen  # noqa: F401
        return True
    except Exception:
        return False


def _spark_disable_compiler():
    """Switch ComfyUI's model compiler off — Spark cannot run under its malloc graph.

    Spark replaces the transformer block forward, so the allocation graph ComfyUI records
    around the diffusion forward no longer matches; on ComfyUI 0.46 the mismatch surfaces as
    a native stack overflow inside comfy_aimdo («aimdo memory compile error»). The flag is
    read per forward, so clearing it here is enough; --disable-comfy-compiler is the
    permanent form of the same thing.
    """
    changed = []
    try:
        import comfy.memory_management as mem
        if getattr(mem, "aimdo_enabled", False):
            mem.aimdo_enabled = False
            changed.append("aimdo")
    except Exception:
        pass
    try:
        from comfy.cli_args import args
        if not getattr(args, "disable_comfy_compiler", False):
            args.disable_comfy_compiler = True
            args.disable_cuda_graphs = True
            changed.append("comfy-compiler")
    except Exception:
        pass
    if changed:
        log("Spark-H3: Comfy model compiler off for this session (" + ", ".join(changed)
            + ") — its malloc graph cannot record Spark's block patch")
    return changed


def _apply_spark(model, accel, steps):
    """Patch the model through Spark's own node. `steps` = model evaluations this run."""
    cls = _spark_class()
    if cls is None:
        raise RuntimeError("Spark-H3 has no node for this GPU (SM86/SM89/SM120 only)")
    _spark_disable_compiler()
    mode = accel["spark_mode"]
    steps = max(1, int(steps or 20))
    # 0.0 is a real preset value (speed), so membership decides, not truthiness
    warm = float(SPARK_WARMUP[mode] if mode in SPARK_WARMUP else (accel.get("spark_warmup") or 0.0))
    out = cls().patch(
        model, mode=mode, steps=steps, warmup_mode="warmup_ratio",
        warmup_ratio=max(0.0, min(1.0, warm)), warmup_steps=max(0, int(round(warm * steps))),
        topk_mode="topk_ratio", topk_ratio=float(accel["spark_topk"]), topk_blocks=228,
        dense_layers=0, min_tokens=12288, strict=bool(accel["spark_strict"]),
        sparse_scope=accel["spark_scope"], dense_backend=accel["spark_dense_backend"],
        reblock_layout="q_reuse_k", tail_granularity="query", producer_chunk=16384,
        chunk_path="none")
    return out[0] if isinstance(out, (tuple, list)) else out


def _sparse_ok():
    return _import_sparse() is not None


def _apply_sparse(model, accel):
    """VSA: keep a share of the attention blocks, dense fallback on short sequences.

    Same defaults as the ComfyUI node: 10% of the blocks, the first two layers dense, the
    head/tail tokens exact; below min_tokens the model uses the dense backend untouched.
    """
    cls = _import_sparse()
    if cls is None:
        raise RuntimeError("block-sparse attention node is not available")
    keep = int(accel.get("sparse_keep") or 10)
    method = "sla" if str(accel.get("sparse_method") or "vsa").lower() == "sla" else "vsa"
    try:
        start = max(0.0, min(1.0, float(accel.get("sparse_start") or 0.0)))
    except (TypeError, ValueError):
        start = 0.0
    out = cls.execute(model, {"selection": method, "selection.keep_percent": keep},
                      start_percent=start, end_percent=1.0, dense_blocks="0,1", min_tokens=12288,
                      extra_tokens=256, sink_conditioning="exact_kv_and_rows", verbose=False)
    return out[0] if isinstance(out, (tuple, list)) else out


HOURGLASS_REF2VA_PREDICTOR = "minimax_h3_r2va_veda_preview_fp8.safetensors"


def _hourglass_class():
    """Use installed Hourglass node rather than duplicating compression logic."""
    try:
        import nodes
        return getattr(nodes, "NODE_CLASS_MAPPINGS", {}).get("MiniMaxH3TokenHourglass")
    except (ImportError, AttributeError):
        return None


def capabilities():
    """Runtime availability for the Settings UI and apply()."""
    veda = _import_veda() is not None
    preds = _veda_predictors() if veda else []
    tea = _import_teacache_apply() is not None
    kitchen = _kitchen_ok()
    sage = _registered("sage") or _registered("sage3")
    flash = _registered("flash")
    return {
        "sparse": _sparse_ok(),
        "spark": _spark_class() is not None and _spark_backend_ok(),
        "spark_kernels": _spark_backend_ok(),
        "spark_node": _spark_class() is not None,
        "kitchen": kitchen,
        "sage": sage,
        "flash": flash,
        "pytorch": _registered("pytorch"),
        "veda": veda,
        "hourglass": _hourglass_class() is not None,
        "veda_predictors": preds,
        "teacache": tea,
        "forecastcache": _forecast_class() is not None,
        "compile": _compile_available(),
        "attention_backends": [b for b in ATTENTION_BACKENDS
                               if b == "pytorch" or (b == "kitchen" and kitchen)
                               or (b == "sage" and sage) or (b == "flash" and flash)],
    }


# ---------------------------------------------------------------- settings
def normalize_accel(raw):
    """Normalize settings.accel; unknown keys dropped, unavailable choices kept (UI disables them)."""
    raw = raw if isinstance(raw, dict) else {}
    out = dict(DEFAULT_ACCEL)
    att = str(raw.get("attention") or out["attention"]).lower().strip()
    if att not in ATTENTION_BACKENDS:
        att = "kitchen"
    out["attention"] = att
    out["sparse"] = bool(raw.get("sparse", False))
    try:
        keep = int(float(raw.get("sparse_keep", 10)))
    except (TypeError, ValueError):
        keep = 10
    out["sparse_keep"] = max(2, min(50, keep))
    meth = str(raw.get("sparse_method") or "vsa").lower().strip()
    out["sparse_method"] = "sla" if meth == "sla" else "vsa"
    try:
        start = float(raw.get("sparse_start", 0.0))
    except (TypeError, ValueError):
        start = 0.0
    out["sparse_start"] = round(max(0.0, min(1.0, start)), 3)
    out["veda"] = bool(raw.get("veda", False))
    out["veda_predictor"] = str(raw.get("veda_predictor") or "")[:300]
    out["hourglass"] = bool(raw.get("hourglass", False))
    out["hourglass_auto"] = raw.get("hourglass_auto") is True
    out["hourglass_audio"] = 0 if str(raw.get("hourglass_audio", 2)) in ("0", "0.0") else 2
    if out["hourglass"] and out["veda"] and not out["veda_predictor"]:
        out["veda_predictor"] = HOURGLASS_REF2VA_PREDICTOR
    for k in ("veda_generated_sparsity","veda_reference_sparsity","veda_full_attention_layers","veda_full_attention_steps"):
        value=raw.get(k)
        out[k]=str(DEFAULT_ACCEL[k] if value is None else value).strip()[:300]
    out["veda_verbose"]=bool(raw.get("veda_verbose",False))
    out["teacache"] = bool(raw.get("teacache", False))
    try:
        thr = float(raw.get("teacache_thresh", 0.15))
    except (TypeError, ValueError):
        thr = 0.15
    out["teacache_thresh"] = round(max(0.05, min(0.5, thr)), 3)
    out["forecastcache"] = bool(raw.get("forecastcache", False))
    try:
        ft = float(raw.get("forecast_threshold", 0.15))
    except (TypeError, ValueError):
        ft = 0.15
    if not math.isfinite(ft):
        ft = 0.15
    out["forecast_threshold"] = round(max(0.05, min(0.30, ft)), 3)
    try:
        fs = int(float(raw.get("forecast_max_skip", 1)))
    except (TypeError, ValueError, OverflowError):
        fs = 1
    out["forecast_max_skip"] = max(1, min(2, fs))
    out["forecast_scope"] = "single" if raw.get("forecast_scope") == "single" else "low"
    out["spark"] = bool(raw.get("spark", False))
    mode = str(raw.get("spark_mode") or "fidelity").lower().strip()
    out["spark_mode"] = mode if mode in SPARK_MODES else "fidelity"
    scope = str(raw.get("spark_scope") or "target-video").lower().strip()
    out["spark_scope"] = scope if scope in SPARK_SCOPES else "target-video"
    be_sp = str(raw.get("spark_dense_backend") or "inherit").lower().strip()
    out["spark_dense_backend"] = be_sp if be_sp in SPARK_DENSE_BACKENDS else "inherit"
    out["spark_strict"] = bool(raw.get("spark_strict", False))
    for key, lo, hi, dflt in (("spark_topk", 0.05, 1.0, 0.2), ("spark_warmup", 0.0, 1.0, 0.1)):
        try:
            v = float(raw.get(key, dflt))
        except (TypeError, ValueError):
            v = dflt
        out[key] = round(max(lo, min(hi, v)), 3)
    out["compile"] = bool(raw.get("compile", False))
    be = str(raw.get("compile_backend") or "inductor")
    out["compile_backend"] = be if be in ("inductor", "cudagraphs") else "inductor"
    return out


def hourglass_mode_conflict(settings):
    s = settings or {}
    return bool(s.get("final_mode") == "luna" or any(s.get(k) for k in (
        "piflow_steps", "codecopsd_enabled", "ultraframe_mode", "segmented_refine",
        "chain_tiled", "motion_sparse_after", "_pass2_external")))


def resolve_auto_profile(settings, caps=None):
    """New-project policy only: choose actual patches without changing canvas/CFG.
    Keep the auto marker across editing; manual requests retain their strict rules.
    Runtime capability loss must not reuse a cache for a different accelerator.
    """
    s = settings or {}
    a = normalize_accel(s.get("accel"))
    if not a["hourglass_auto"]:
        return a
    a.update(attention="kitchen", sparse=False, spark=False, teacache=False,
             forecastcache=False, compile=False, veda=False, hourglass=False,
             hourglass_audio=2, veda_predictor=HOURGLASS_REF2VA_PREDICTOR,
             veda_generated_sparsity="32", veda_reference_sparsity="32",
             veda_full_attention_layers="0,1,49", veda_full_attention_steps="",
             veda_verbose=True)
    if caps is not None and not caps.get("kitchen"):
        raise RuntimeError("Automatic Ref2VA acceleration requires Kitchen INT8; select another mode explicitly.")
    if hourglass_mode_conflict(s):
        return a
    from . import h3s_core as core
    kind = "draft" if s.get("quality") == "draft" or s.get("final_mode") == "refine" else "full"
    w, h = core.work_resolution(s, kind)
    cfg = (s.get("draft_cfg") if kind == "draft" else 0) or s.get("cfg", 1.0)
    a["veda"] = True
    a["hourglass"] = w % 64 == 0 and h % 64 == 0 and abs(float(cfg) - 1.0) <= 1e-6
    if caps is not None:
        if not caps.get("veda") or HOURGLASS_REF2VA_PREDICTOR not in caps.get("veda_predictors", []):
            log("Automatic profile: Ref2VA VEDA unavailable; Kitchen only for this run")
            a.update(hourglass_auto=False, hourglass=False, veda=False)
        elif a["hourglass"] and not caps.get("hourglass"):
            log("Automatic profile: Hourglass unavailable; Kitchen + VEDA for this run")
            a.update(hourglass_auto=False, hourglass=False)
    return a


def accel_key(settings):
    """Requested patches that can affect a take; empty tuple means Kitchen-only."""
    s = settings or {}
    a = resolve_auto_profile(s)
    key = []
    if a["attention"] != "kitchen":
        key.append(("attention", a["attention"]))
    if a["spark"]:
        mode = a["spark_mode"]
        key.append(("spark", mode, a["spark_topk"], SPARK_WARMUP.get(mode, a["spark_warmup"]),
                    a["spark_scope"], a["spark_dense_backend"], a["spark_strict"],
                    max(1, int(s.get("steps") or 20))))
    else:
        if a["sparse"]:
            key.append(("sparse", a["sparse_method"], a["sparse_keep"], a["sparse_start"]))
        if a["veda"]:
            key.append(("veda", a["veda_predictor"], a["veda_generated_sparsity"], a["veda_reference_sparsity"], a["veda_full_attention_layers"], a["veda_full_attention_steps"], a["veda_verbose"]))
    if a["hourglass"]:
        key.append(("hourglass_v2", a["hourglass_audio"]))
    if a["teacache"]:
        key.append(("teacache", a["teacache_thresh"]))
    if a["forecastcache"]:
        key.append(("forecastcache_v1", a["forecast_threshold"], a["forecast_max_skip"], a["forecast_scope"]))
    if a["compile"]:
        key.append(("compile", a["compile_backend"]))
    return tuple(key)


def accel_sig(settings):
    """Identity of the patched model used by Resolver."""
    return (int((settings or {}).get("steps") or 20), *accel_key(settings))


# ---------------------------------------------------------------- apply
def _pick_attention_fn(name, caps):
    attn = _attn_mod()
    if attn is None:
        return None, None
    order = []
    if name == "kitchen" and caps["kitchen"]:
        order = ["comfy_kitchen_int8"]
    elif name == "sage" and caps["sage"]:
        order = ["sage3", "sage"]
    elif name == "flash" and caps["flash"]:
        order = ["flash"]
    elif name == "pytorch":
        order = ["pytorch"]
    else:
        # requested backend missing → kitchen if possible, else pytorch
        if caps["kitchen"]:
            order = ["comfy_kitchen_int8"]
            name = "kitchen"
        else:
            order = ["pytorch"]
            name = "pytorch"
    for n in order:
        fn = attn.get_attention_function(n, None)
        if fn is not None:
            return fn, name
    return attn.get_attention_function("pytorch", None), "pytorch"



# Per-call dense fallback around whatever attention override Veda installed.
# Short sequences, unsupported dtypes/shapes, or a missing kernel stay dense;
# failures log once; install is idempotent; ON_CLEANUP resets the log set.
VEDA_MIN_TOKENS = 12288


class _VedaGuard:
    def __init__(self, min_tokens=VEDA_MIN_TOKENS):
        self.min_tokens = int(min_tokens)
        self.installed = set()
        self._logged = set()

    def reset(self):
        self._logged.clear()

    def log_once(self, key, msg):
        if key in self._logged:
            return
        self._logged.add(key)
        log(f"veda-guard: {msg}")


def _wrap_veda_dense_fallback(model, min_tokens=VEDA_MIN_TOKENS):
    """Install an outer optimized_attention_override that falls back to dense/previous.
    Chains the override Veda (or anything else) already put on the model."""
    try:
        import comfy.patcher_extension as pe
    except Exception:
        pe = None
    guard = _VedaGuard(min_tokens)
    m = model
    to = (getattr(m, "model_options", None) or {}).setdefault("transformer_options", {})
    previous = to.get("optimized_attention_override")

    def make_override(prev):
        def override(func, q, k, v, heads, mask=None, attn_precision=None,
                     skip_reshape=False, skip_output_reshape=False, **kwargs):
            # true dense = original SDPA, skipping Veda/prev (used for short seq / bad dtype / errors)
            def true_dense():
                return func(q, k, v, heads, mask=mask, attn_precision=attn_precision,
                            skip_reshape=skip_reshape, skip_output_reshape=skip_output_reshape, **kwargs)

            def via_prev():
                if prev is None:
                    return true_dense()
                return prev(func, q, k, v, heads, mask=mask, attn_precision=attn_precision,
                            skip_reshape=skip_reshape, skip_output_reshape=skip_output_reshape, **kwargs)

            tokens = int(q.shape[2] if skip_reshape else q.shape[1])
            if tokens < guard.min_tokens:
                guard.log_once(("short", tokens), f"dense ({tokens} tokens < min_tokens {guard.min_tokens})")
                return true_dense()
            try:
                import torch
                if getattr(q, "device", None) is not None and q.device.type != "cuda":
                    guard.log_once(("device", str(q.device)), f"dense (device {q.device})")
                    return true_dense()
                if q.dtype not in (torch.bfloat16, torch.float16, torch.float32):
                    guard.log_once(("dtype", str(q.dtype)), f"dense (dtype {q.dtype})")
                    return true_dense()
                if q.shape != k.shape or q.shape != v.shape:
                    guard.log_once(("shape", tuple(q.shape)), "dense (cross-attn / GQA)")
                    return true_dense()
            except Exception as e:
                guard.log_once(("check", str(e)), f"dense (check failed: {e})")
                return true_dense()
            try:
                return via_prev()
            except Exception as e:
                guard.log_once(("err", type(e).__name__), f"sparse/veda failed ({e}); dense fallback")
                return true_dense()
        return override

    def install(transformer_options):
        cur = transformer_options.get("optimized_attention_override")
        if cur in guard.installed:
            return
        # chain whatever is current (Veda's override after apply)
        ov = make_override(cur)
        guard.installed.add(ov)
        transformer_options["optimized_attention_override"] = ov

    install(to)
    if pe is not None and hasattr(m, "add_callback_with_key"):
        try:
            m.add_callback_with_key(
                pe.CallbacksMP.ON_PREPARE_STATE, "h3l_veda_guard",
                lambda model_patcher, timestep, model_options: install(model_options["transformer_options"]))
            m.add_callback_with_key(
                pe.CallbacksMP.ON_CLEANUP, "h3l_veda_guard",
                lambda model_patcher, model_options=None, **kw: guard.reset())
        except Exception as e:
            log(f"veda-guard callbacks skipped: {e}")
    return m


def _apply_veda(model, accel):
    pack = _import_veda()
    if pack is None:
        raise RuntimeError("Veda Sparse Attention is not installed")
    comfy_patch, veda_settings, veda_nodes = pack
    # ensure models/veda is registered
    try:
        veda_nodes.register_model_folder()
    except Exception:
        pass
    preds = _veda_predictors()
    name = accel.get("veda_predictor") or (preds[0] if preds else "")
    if not name or name not in preds:
        raise RuntimeError(
            "Veda predictor missing: put a .safetensors in models/veda/ "
            "(e.g. minimax_h3_t2va_veda_8nfe_600step_preview_fp8.safetensors)")
    # reuse the node's path helper when present
    path = None
    try:
        path = veda_nodes._predictor_path(name)
    except Exception:
        import folder_paths
        path = folder_paths.get_full_path("veda", name)
    bundle = veda_nodes._bundle(path)
    original_accel=accel
    accel=normalize_accel(accel)
    def indices(key,maximum):
        import re
        value=accel[key]
        if any(int(n)>maximum for n in re.findall(r"\d+",value)):
            raise ValueError(f"{key}: index exceeds {maximum}")
        return veda_settings.parse_index_list(value,key)
    settings = veda_settings.VedaSettings(
        generated=veda_settings.parse_sparsity(
            accel["veda_generated_sparsity"], "generated_sparsity", bundle.generated),
        reference=veda_settings.parse_sparsity(
            accel["veda_reference_sparsity"], "reference_sparsity", bundle.reference),
        dense_layers=indices("veda_full_attention_layers",49),
        dense_steps=indices("veda_full_attention_steps",999),
        verbose=accel["veda_verbose"])
    patched, _patch = comfy_patch.apply(model, bundle, settings, None)
    # Tested stack uses VEDA's own layout fallback after token compression.
    # Preserve the Studio outer guard for every legacy VEDA-only run.
    if accel["hourglass"]:
        return patched
    # outer dense-fallback guard (min_tokens / dtype / kernel errors)
    min_tok = int(original_accel.get("veda_min_tokens") or VEDA_MIN_TOKENS)
    return _wrap_veda_dense_fallback(patched, min_tokens=min_tok)


def _forecast_class():
    """Native ComfyUI 0.50 node. Do not depend on third-party or reimplement its prediction."""
    try:
        from comfy_extras.nodes_easycache import ForecastCacheNode
        return ForecastCacheNode
    except (ImportError, AttributeError):
        return None


def forecast_stage(settings, stage):
    a = normalize_accel((settings or {}).get("accel"))
    stages = ("draft", "luna_low") if a["forecast_scope"] == "low" else ("single",)
    return a["forecastcache"] and stage in stages


def apply_forecast(model, settings, stage, steps, logger=None):
    """Apply only to a fresh sampling-stage clone, never to the shared resolver or high pass."""
    if not forecast_stage(settings, stage):
        return model
    a = normalize_accel(settings.get("accel"))
    if a["attention"] != "kitchen" or not _kitchen_ok():
        raise ValueError("ForecastCache requires the Kitchen attention backend (no SDPA fallback).")
    conflict = [k for k in ("teacache", "veda", "spark", "sparse", "compile", "hourglass") if a[k]]
    if settings.get("codecopsd_enabled"):
        conflict.append("CodecOPSD")
    if settings.get("piflow_steps"):
        conflict.append("pi-H3")
    if conflict:
        raise ValueError("ForecastCache clean A/B: disable " + ", ".join(conflict))
    opts = (getattr(model, "model_options", {}) or {}).get("transformer_options", {}) or {}
    if any(k in opts for k in ("easycache", "forecast_cache", "teacache", "lazycache", "spectrum_cache")):
        raise ValueError("ForecastCache cannot be stacked with an externally patched diffusion cache.")
    if int(steps) < 4:
        raise ValueError("ForecastCache needs at least four sampler steps (three computed observations).")
    cls = _forecast_class()
    if cls is None:
        raise RuntimeError("ForecastCache is unavailable; ComfyUI >= 0.50 required.")
    # Native node clones the incoming model and resets its holder for each sample.
    attn = _attn_mod()
    kitchen = attn.get_attention_function("comfy_kitchen_int8", None) if attn is not None else None
    if kitchen is None:
        raise RuntimeError("ForecastCache requires the installed Kitchen attention function.")
    patched = cls.execute(model, reuse_threshold=a["forecast_threshold"],
                          start_percent=0.15, end_percent=0.9,
                          max_skip=a["forecast_max_skip"])[0]
    # Explicitly reinstall the known Kitchen function on this isolated clone.
    # Do not inherit the resolver's optional fallback if it was unable to patch.
    patched.set_model_optimized_attention(kitchen)
    (logger or log)(f"  ForecastCache {stage}: threshold={a['forecast_threshold']}, max_skip={a['forecast_max_skip']}; high/refine never patched")
    return patched


def _apply_teacache(model, accel):
    fn = _import_teacache_apply()
    if fn is None:
        raise RuntimeError("TeaCache node is not installed")
    return fn(model, thresh=accel.get("teacache_thresh", 0.15))


def _apply_compile(model, accel):
    from comfy_api.torch_helpers import set_torch_compile_wrapper
    m = model.clone(disable_dynamic=True) if hasattr(model, "clone") else model.clone()
    try:
        set_torch_compile_wrapper(model=m, backend=accel.get("compile_backend") or "inductor",
                                  options={"guard_filter_fn": lambda entries: [("transformer_options" not in e.name) for e in entries]})
    except TypeError:
        set_torch_compile_wrapper(model=m, backend=accel.get("compile_backend") or "inductor")
    return m


def validate_hourglass(settings, caps=None, *, width=None, height=None, cfg=None):
    """Fail closed for the opt-in profile; never silently relabel a dense run."""
    s = settings or {}
    a = normalize_accel(s.get("accel"))
    if not a["hourglass"]:
        return a
    caps = capabilities() if caps is None else caps
    conflicts = [k for k in ("sparse", "spark", "teacache", "forecastcache", "compile") if a[k]]
    conflicts += [k for k in ("piflow_steps", "codecopsd_enabled", "ultraframe_mode",
                              "segmented_refine", "chain_tiled", "motion_sparse_after",
                              "_pass2_external") if s.get(k)]
    if s.get("final_mode") == "luna":
        conflicts.append("luna")
    if conflicts:
        raise ValueError("Hourglass: incompatible settings: " + ", ".join(conflicts))
    if a["attention"] != "kitchen" or not caps.get("kitchen"):
        raise ValueError("Hourglass requires Kitchen INT8 attention; no SDPA fallback.")
    if not caps.get("hourglass"):
        raise RuntimeError("Hourglass node unavailable. Install ComfyUI-H3-Hourglass and restart ComfyUI.")
    if a["veda"] and (not caps.get("veda") or
                      a["veda_predictor"] != HOURGLASS_REF2VA_PREDICTOR or
                      a["veda_predictor"] not in caps.get("veda_predictors", [])):
        raise ValueError("Hourglass + VEDA requires the tested Ref2VA predictor: " + HOURGLASS_REF2VA_PREDICTOR)
    if not a["hourglass_auto"] and width is not None and height is not None and (width % 64 or height % 64):
        raise ValueError(f"Hourglass: {width}x{height} is not aligned to 64 pixels; adjust this pass canvas.")
    if not a["hourglass_auto"] and cfg is not None and abs(float(cfg) - 1.0) > 1e-6:
        raise ValueError("Hourglass profile requires CFG=1 in each sampling pass.")
    return a


def apply_hourglass_stage(model, settings, stage, width, height, cfg, *, masked=False):
    """Fresh, stateful Hourglass wrapper for a sampling pass, after shift and VEDA."""
    a = normalize_accel((settings or {}).get("accel"))
    if not a["hourglass"]:
        return model
    a = validate_hourglass(settings, width=width, height=height, cfg=cfg)
    if masked:
        log(f"Hourglass stage={stage} bypass: A/V mask or locked continuation; "
            f"preserving mask, backend=Kitchen veda={a['veda']}")
        return model
    if a["hourglass_auto"] and (width % 64 or height % 64 or abs(float(cfg) - 1.0) > 1e-6):
        log(f"Hourglass stage={stage} bypass: auto geometry/CFG {width}x{height}, {cfg}; "
            f"backend=Kitchen veda={a['veda']}")
        return model
    cls = _hourglass_class()
    if cls is None:
        raise RuntimeError("Hourglass node disappeared")
    patched = cls().patch(
        model, first_blocks=6, last_blocks=14, start_sigma=1.0, end_sigma=0.0,
        keep_norm=False, detail_percent=0.0, face_percent=9.0, native_every=0,
        size_bias=0.0, light_blocks=0, adaptive_percent=16.0, hierarchical=True,
        preserve_audio=a["hourglass_audio"], temporal_protection=0.2,
        temporal_consistency=0.3, dynamic=False, early_exit=False, live_metrics=False)
    if not isinstance(patched, (tuple, list)) or not patched or patched[0] is None or patched[0] is model:
        raise RuntimeError("Hourglass did not return a freshly patched model")
    log(f"Hourglass stage={stage} canvas={width}x{height} audio={a['hourglass_audio']} "
        f"backend=Kitchen veda={a['veda']}")
    return patched[0]


def apply(model, settings):
    """Clone `model` and apply the project's accel settings. Returns the (possibly same) model.
    Failures of optional patches are logged and skipped so a run still proceeds."""
    if model is None:
        return None
    accel = normalize_accel((settings or {}).get("accel"))
    caps = capabilities()
    if accel["hourglass"]:
        validate_hourglass(settings, caps)
        fn, used_name = _pick_attention_fn("kitchen", caps)
        if fn is None or used_name != "kitchen":
            raise RuntimeError("Hourglass: Kitchen INT8 attention is unavailable.")
        model = model.clone()
        model.set_model_optimized_attention(fn)
        if accel["veda"]:
            model = _apply_veda(model, accel)
        log("applied: Kitchen" + (", VEDA Ref2VA" if accel["veda"] else "") +
            "; Hourglass will be attached fresh per sampling stage")
        return model
    used = []
    # 1) dense attention backend
    fn, used_name = _pick_attention_fn(accel["attention"], caps)
    if fn is not None:
        try:
            m = model.clone()
            m.set_model_optimized_attention(fn)
            model = m
            used.append(f"attention={used_name}")
        except Exception as e:
            log(f"attention backend failed ({used_name}): {e}")
    # 1a) Spark-H3 replaces the attention core itself: VSA and Veda are not stacked on it
    if accel["spark"]:
        if not caps["spark"]:
            log("Spark-H3 requested but no Spark node matches this GPU — skipped")
        else:
            if accel["sparse"] or accel["veda"]:
                log("Spark-H3 is on: VSA and Veda are not stacked on it this run")
            try:
                model = _apply_spark(model, accel, (settings or {}).get("steps"))
                used.append(f"spark({accel['spark_mode']} {int(accel['spark_topk'] * 100)}%)")
            except Exception as e:
                log(f"Spark-H3 failed: {e}")
    # 1b) block-sparse attention (ComfyUI core node, no extra pack)
    if accel["sparse"] and not accel["spark"]:
        if not caps["sparse"]:
            log("sparse attention requested but the ComfyUI block-sparse node is missing — skipped")
        else:
            try:
                model = _apply_sparse(model, accel)
                used.append(f"sparse({accel['sparse_method']} {accel['sparse_keep']}%)")
            except Exception as e:
                log(f"sparse attention failed: {e}")
    # 2) Veda (sparse override on top of the dense backend)
    if accel["veda"] and not accel["spark"]:
        if not caps["veda"]:
            log("Veda requested but the custom node is not importable — skipped")
        else:
            try:
                model = _apply_veda(model, accel)
                used.append("veda")
            except Exception as e:
                log(f"Veda failed: {e}")
    # 3) TeaCache
    if accel["teacache"]:
        if not caps["teacache"]:
            log("TeaCache requested but no compatible node is installed — skipped")
        else:
            try:
                model = _apply_teacache(model, accel)
                used.append("teacache")
            except Exception as e:
                log(f"TeaCache failed: {e}")
    # 4) torch.compile last (wraps the patched forward)
    if accel["compile"]:
        if not caps["compile"]:
            log("torch.compile requested but comfy_api.torch_helpers is unavailable — skipped")
        else:
            try:
                model = _apply_compile(model, accel)
                used.append(f"compile={accel['compile_backend']}")
            except Exception as e:
                log(f"torch.compile failed: {e}")
    if used:
        log("applied: " + ", ".join(used))
    return model
