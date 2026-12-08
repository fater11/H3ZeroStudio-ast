"""Optional research-only CodecOPSD bridge. No upstream source is vendored in Lab."""
from collections import OrderedDict
from pathlib import Path
import importlib
import sys
import types

COMMIT = "9044a3e670d210cbd32be5acf007bb59feeab787"
FILENAME = "codecopsd_minimax_h3_ref2va.safetensors"
DROPS = (50, 66, 70)
MAX_RGB_BYTES = 1024**3
MAX_MASK_BYTES = 8*1024**2
ROOT = Path(__file__).resolve().parent.parent / "ComfyUI-CodecOPSD"


def active(settings, kind, videos):
    return settings.get("codecopsd_enabled") is True and kind in ("full","draft") and bool(videos)


def validate(settings):
    a = settings.get("accel") or {}
    bad = [k for k in ("spark","sparse","teacache","compile") if a.get(k)]
    if a.get("veda") and not (settings.get("codecopsd_veda_experiment") is True
                              and settings.get("codecopsd_drop",66)==50
                              and settings.get("final_mode")=="full"):
        bad.append("veda (experimental combination requires explicit opt-in, 50%, single pass)")
    if a.get("attention","kitchen") != "kitchen":
        bad.append("attention (Kitchen required)")
    if (settings.get("memsave") or {}).get("mode","auto") != "off":
        bad.append("memory saving (FFN chunking)")
    for k in ("piflow_steps","segmented_refine","chain_tiled","motion_sparse_after"):
        if settings.get(k):
            bad.append(k)
    if settings.get("final_mode") == "luna":
        bad.append("Low/High")
    if bad:
        raise ValueError("CodecOPSD research mode: disable incompatible settings: "+", ".join(bad))
    if settings.get("codecopsd_drop",66) not in DROPS:
        raise ValueError("CodecOPSD: unsupported drop rate")


def backend(part):
    if not (ROOT/"UPSTREAM_COMMIT.txt").is_file() or (ROOT/"UPSTREAM_COMMIT.txt").read_text().strip()!=COMMIT:
        raise RuntimeError("CodecOPSD: pinned official backend is missing; install ComfyUI-CodecOPSD")
    # Prefer the exact upstream module already loaded by ComfyUI.
    target=(ROOT/(part+".py")).resolve()
    for mod in tuple(sys.modules.values()):
        name=getattr(mod,"__file__",None)
        if name and Path(name).resolve()==target:
            return mod
    package="_h3zs_codecopsd_official"
    if package not in sys.modules:
        ns=types.ModuleType(package)
        ns.__path__=[str(ROOT)]
        ns.__package__=package
        sys.modules[package]=ns
    return importlib.import_module(package+"."+part)


def lora_name():
    import folder_paths
    matches=[n for n in folder_paths.get_filename_list("loras")
             if n.replace("\\","/").rsplit("/",1)[-1].lower()==FILENAME]
    if len(matches)!=1:
        raise RuntimeError("CodecOPSD: expected exactly one "+FILENAME+" in models/loras")
    return matches[0]


def environment():
    import folder_paths
    from safetensors import safe_open
    name=lora_name()
    p=Path(folder_paths.get_full_path_or_raise("loras",name))
    st=p.stat()
    with safe_open(str(p),framework="pt") as f:
        meta=f.metadata() or {}
        if float(meta.get("lora_alpha",0))<=0:
            raise ValueError("CodecOPSD: incorrect LoRA metadata")
    glue=backend("codecopsd_glue")
    problem=glue.reader_problem()
    if problem:
        raise RuntimeError("CodecOPSD: "+problem)
    if glue.CODE_SOURCE!="codecopsd_lib/ (bundled)":
        raise RuntimeError("CodecOPSD: external CODECOPSD_SRC override not supported")
    return [COMMIT,name.replace("\\","/"),st.st_size,st.st_mtime_ns]


def video_mask(frames, latent, drop, cache=None, log=print):
    import torch
    if frames.ndim!=4 or frames.shape[-1]!=3 or frames.shape[1]%32 or frames.shape[2]%32:
        raise ValueError("CodecOPSD: reference must be RGB on a 32-pixel grid")
    expected=latent.shape[2]*((latent.shape[3]+1)//2)*((latent.shape[4]+1)//2)
    stamp=getattr(frames,"_h3zs_source_stamp",None)
    key=(stamp,tuple(frames.shape),int(drop)) if stamp is not None else None
    if key is not None and cache is not None and key in cache:
        keep=cache[key];cache.move_to_end(key)
        if keep.numel()!=expected:
            raise ValueError("CodecOPSD: stale mask geometry")
        log(f"  CodecOPSD: reference mask cache HIT ({int(keep.sum())}/{expected})")
        return keep.clone()
    nbytes=frames.numel()
    if nbytes>MAX_RGB_BYTES:
        raise RuntimeError("CodecOPSD: reference exceeds 1 GiB RGB8 limit; shorten reference")
    from .h3s_disk_chain import require_frame_ram
    require_frame_ram(nbytes*3,"CodecOPSD reference pruning")
    # No FP32 staging files; quantize bounded batches into CPU RGB8.
    rgb=torch.empty(tuple(frames.shape),dtype=torch.uint8,device="cpu")
    for start in range(0,len(frames),8):
        batch=frames[start:start+8].detach().to(device="cpu",dtype=torch.float32)
        rgb[start:start+len(batch)].copy_((batch.clamp(0,1)*255).round().to(torch.uint8))
    glue=backend("codecopsd_glue")
    gaze=glue.gazer.prune(rgb.permute(0,3,1,2),glue.GAZE_KINDS["video"],glue.gazer.MINIMAX_H3,
                         float(drop)/100,vlm=False,overrides={"video":{"select":"exact"}})
    keep=gaze.keep.reshape(-1).bool().cpu().contiguous()
    if keep.numel()!=expected or not bool(keep.any()):
        raise RuntimeError(f"CodecOPSD: mask geometry {keep.numel()} != {expected} or empty mask")
    if key is not None and cache is not None and keep.numel()<=MAX_MASK_BYTES:
        while cache and (len(cache)>=32 or sum(v.numel() for v in cache.values())+keep.numel()>MAX_MASK_BYTES):
            cache.popitem(last=False)
        cache[key]=keep.clone()
    log(f"  CodecOPSD: video reference rows {int(keep.sum())}/{expected} kept; actual drop {100*(1-float(keep.sum())/expected):.1f}%")
    return keep


def patch_model(model,log=print,settings=None):
    from . import h3s_accel as accel
    dm=getattr(getattr(model,"model",None),"diffusion_model",None)
    if type(dm).__name__!="MiniMaxH3Model" or not hasattr(dm,"blocks"):
        raise ValueError("CodecOPSD requires native MiniMax H3 Ref2VA")
    if len(dm.blocks)!=50:
        raise ValueError("CodecOPSD: expected 50-block H3 transformer")
    to=(getattr(model,"model_options",None) or {}).get("transformer_options",{})
    if to.get("patches_replace"):
        raise ValueError("CodecOPSD: existing block replacements conflict with reference-row LoRA")
    from comfy.patcher_extension import WrappersMP
    if hasattr(model,"get_all_wrappers") and model.get_all_wrappers(WrappersMP.DIFFUSION_MODEL):
        raise ValueError("CodecOPSD: another diffusion-model wrapper is already installed")
    if any(".blocks." in k or k.startswith("blocks.") for k in (getattr(model,"object_patches",None) or {})):
        raise ValueError("CodecOPSD: existing block object patch is incompatible")
    fn,kind=accel._pick_attention_fn("kitchen",accel.capabilities())
    if fn is None or kind!="kitchen":
        raise RuntimeError("CodecOPSD: Kitchen attention unavailable; no SDPA fallback")
    # Reassert the actual verified backend, not just its settings.
    m=model.clone()
    combined=bool((settings or {}).get("accel",{}).get("veda"))
    if combined:
        validate(settings)
        from comfy.patcher_extension import CallbacksMP
        if not (hasattr(m,"get_callbacks") and m.get_callbacks(CallbacksMP.ON_PREPARE_STATE,"veda_sparse_attention")
                and m.get_callbacks(CallbacksMP.ON_CLEANUP,"veda_sparse_attention")):
            raise RuntimeError("CodecOPSD+VEDA: expected installed VEDA lifecycle callbacks")
        previous=to.get("optimized_attention_override")
        if previous is None:
            raise RuntimeError("CodecOPSD+VEDA: attention override missing")
    else:
        m.set_model_optimized_attention(fn)
    name=lora_name()
    out=backend("nodes").CodecOPSDLoRA.execute(m,name,strength=1.0,sage_attention=False).result[0]
    if combined:
        oto=out.model_options["transformer_options"]
        if oto.get("optimized_attention_override") is not previous:
            raise RuntimeError("CodecOPSD+VEDA: VEDA override overwritten")
        if not out.get_callbacks(CallbacksMP.ON_PREPARE_STATE,"veda_sparse_attention"):
            raise RuntimeError("CodecOPSD+VEDA: VEDA prepare callback lost")
        log("  CodecOPSD+VEDA EXPERIMENT: original VEDA override retained; pruned reference spans may remain global")
    log("  CodecOPSD: official reference-row LoRA patched on clone; Kitchen; images/text kept dense")
    return out
