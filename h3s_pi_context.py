"""Experimental RGB context preparation for single-pass MiniMax H3 pi.

This is a Lab-native ablation suite, not a byte-for-byte WanGP port.
Only carried context is modified. Source takes, new frames and audio are not
colour-corrected here. Cache entries are separate from plain RGB recycle.
"""
import hashlib
import json
from pathlib import Path
import torch

from . import h3s_core as core, h3s_atomic as atomic, h3s_pi_recycle as recycle
from . import h3s_pi_local as local
from . import h3s_pi_wangp as wangp

FREQ_MODES = ("freq_anchor_h25", "freq_anchor_h50", "freq_anchor_midhigh", "freq_anchor_midhigh_color")
MODES = ("off", "taper_noise", "color_anchor", "history_anchor", "history_first") + FREQ_MODES + local.MODES + (wangp.MODE,)


def needs_scene_stats(mode):
    return mode == "color_anchor" or mode in FREQ_MODES + local.MODES


def scene_stats(frames,mode):
    if mode in local.MODES: return local.stats(frames)
    return frequency_stats(frames) if mode in FREQ_MODES else rgb_stats(frames)


def validate_settings(s):
    mode = s.get("pi_context_prepare") or "off"
    if mode not in MODES:
        raise ValueError("Unknown pi context preparation mode")
    if mode != "off" and (s.get("piflow_steps") not in (2,4)
            or not s.get("piflow_reencode_overlap") or s.get("pi_nondwd")
            or s.get("latent_norm","off") != "off" or s.get("final_mode","full") != "full"):
        raise ValueError("Prepared RGB context requires single-pass pi-DWD + reencode + latent_norm off")
    if mode in FREQ_MODES + local.MODES and (s.get("context_carry") != "latent"
            or s.get("continuation_method") != "overlap"
            or s.get("lock_overlap",True) or not s.get("pi_scene_ref")
            or s.get("ld_context","off") != "off" or s.get("legacy_continuation")
            or s.get("motion_masked_hold") or s.get("pi_masked_hold")
            or s.get("pi_dynamic_mask") or s.get("motion_drop")
            or s.get("motion_decode_context") or s.get("motion_sparse_after")):
        raise ValueError("Frequency Anchor requires unlocked latent RGB overlap + Scene Ref without other motion modes")
    if mode in ("history_anchor", "history_first", wangp.MODE) and (s.get("context_carry") != "keyframe"
            or s.get("continuation_method") != "overlap"
            or s.get("lock_overlap",True) or s.get("motion_masked_hold") or s.get("pi_dynamic_mask")):
        raise ValueError("History Anchor requires keyframe-only, overlap, no lock/mask")
    if mode in ("history_first",wangp.MODE) and (not s.get("pi_audio_guide_only")
            or not s.get("audio_seam_lock", True) or s.get("continuity_ref", True)
            or s.get("ld_context", "off") != "off" or s.get("legacy_continuation")
            or s.get("pi_masked_hold") or s.get("motion_drop") or s.get("motion_decode_context")
            or s.get("motion_sparse_after") or s.get("self_anchor_voice")
            or s.get("video_ramp_frames") or s.get("chain_tiled")):
        raise ValueError("History + First pilot requires audio guide only, unlocked overlap, no other continuation guides")
    if mode == wangp.MODE and (s.get("anchor") or s.get("latent_norm","off")!="off"):
        raise ValueError("WanGP window requires no post-sampling latent calibration")
    if s.get("pi_audio_guide_only") and (s.get("piflow_steps") not in (2,4)
            or not s.get("audio_seam_lock",True)):
        raise ValueError("Audio Guide Only requires pi2/4 and audio_seam_lock enabled")
    if s.get("pi_scene_ref") and (s.get("piflow_steps") not in (2,4)
            or s.get("continuity_ref",True)):
        raise ValueError("Fixed Scene Ref requires pi2/4 and continuity_ref disabled")
    if s.get("pi_dynamic_mask") and (s.get("piflow_steps") not in (2,4)
            or not s.get("motion_masked_hold") or not s.get("pi_masked_hold")
            or not s.get("lock_overlap",True) or s.get("context_carry") != "latent"
            or s.get("latent_norm","off") != "off" or core.pi_hold_denoise(s)
            or s.get("video_ramp_frames") or s.get("final_mode","full") != "full"):
        raise ValueError("Dynamic pi mask requires single-pass pi2/4 locked latent Masked Hold without static soft/ramp/norm")
    if s.get("pi_nondwd") and (s.get("piflow_steps") not in (2,4)
            or s.get("piflow_reencode_overlap")):
        raise ValueError("Non-DWD pilot requires pi2/4 without RGB recycle")


def adapter_is_dwd(path):
    """Match the installed LakonLab loader: only dwd_* tensor keys trigger its DWD head."""
    with open(path,"rb") as f:
        n = int.from_bytes(f.read(8),"little")
        if not 0 < n <= 64 * 1024 * 1024:
            raise ValueError("pi-H3: invalid safetensors adapter header")
        header = json.loads(f.read(n))
    if not isinstance(header,dict) or not any(k != "__metadata__" for k in header):
        raise ValueError("pi-H3: empty safetensors adapter")
    return any(k.startswith("dwd_") for k in header)


def validate_adapter(path, nondwd):
    actual_dwd = adapter_is_dwd(path)
    if actual_dwd == bool(nondwd):
        expected = "Non-DWD" if nondwd else "DWD"
        actual = "DWD" if actual_dwd else "Non-DWD"
        raise ValueError(f"pi-H3: selected {expected}, adapter tensors indicate {actual}; select matching weights")


def scene_ref_frame(frames):
    """Keep only one immutable RGB image, not the scene's whole decoded video."""
    if not isinstance(frames,torch.Tensor) or frames.ndim != 4 or frames.shape[-1] != 3 or not len(frames):
        raise ValueError("pi Scene Ref: invalid scene opener")
    image = frames[:1].detach().float().cpu().contiguous().clone()
    if not bool(torch.isfinite(image).all()):
        raise ValueError("pi Scene Ref: nonfinite scene image")
    return (image.clamp_(0,1)*255).round_().div_(255)


def rgb_stats(frames):
    if not isinstance(frames,torch.Tensor) or frames.ndim != 4 or frames.shape[-1] != 3 or not len(frames):
        raise ValueError("pi Color Anchor: invalid RGB frame tensor")
    # Small deterministic sample; quantization matches the VAE recycle input.
    x = frames[::max(1,len(frames)//8),::8,::8,:].detach().float().cpu()
    if not bool(torch.isfinite(x).all()):
        raise ValueError("pi Color Anchor: nonfinite RGB values")
    x = (x.clamp(0,1)*255).round().div_(255).reshape(-1,3)
    return (x.mean(0),x.std(0,unbiased=False).clamp_min(.02))


def _gaussian_luma(y, sigma):
    # N1HW, separable normalized Gaussian, replicate boundaries.
    import torch.nn.functional as F
    radius = int(3*sigma+.5)
    x = torch.arange(-radius,radius+1,dtype=y.dtype,device=y.device)
    k = torch.exp(-.5*(x/sigma)**2)
    k = k/k.sum()
    z = F.conv2d(F.pad(y,(radius,radius,0,0),mode="replicate"),k.view(1,1,1,-1))
    return F.conv2d(F.pad(z,(0,0,radius,radius),mode="replicate"),k.view(1,1,-1,1))


def _frequency_bands(frames):
    y = (frames[...,0]*.2126 + frames[...,1]*.7152 + frames[...,2]*.0722).unsqueeze(1)
    fine = _gaussian_luma(y,1.1)
    coarse = _gaussian_luma(y,2.4)
    return y-fine,fine-coarse


def frequency_stats(frames):
    if not isinstance(frames,torch.Tensor) or frames.ndim != 4 or frames.shape[-1]!=3 or not len(frames):
        raise ValueError("Frequency Anchor: invalid RGB input")
    idx = torch.linspace(0,len(frames)-1,min(5,len(frames))).round().long()
    samples = frames[idx].detach().float().cpu().contiguous()
    if not bool(torch.isfinite(samples).all()):
        raise ValueError("Frequency Anchor: nonfinite RGB")
    samples = (samples.clamp(0,1)*255).round().div_(255)
    energy = torch.zeros(2,dtype=torch.float64)
    count = 0
    for chunk in samples.split(1):
        hi,mid = _frequency_bands(chunk)
        energy += torch.tensor([float(hi.square().sum()),float(mid.square().sum())],dtype=torch.float64)
        count += hi.numel()
    return {"rms":(energy/count).sqrt().clamp_min(.002).tolist(),"rgb":rgb_stats(samples)}


def frequency_pixels(frames,mode,anchor_stats,log=lambda _:None):
    if not isinstance(anchor_stats,dict) or "rms" not in anchor_stats or "rgb" not in anchor_stats:
        raise ValueError("Frequency Anchor: missing opener stats")
    target = torch.as_tensor(anchor_stats["rms"],dtype=torch.float64)
    if target.shape!=(2,) or not bool(torch.isfinite(target).all()) or bool((target<=0).any()):
        raise ValueError("Frequency Anchor: invalid opener energy")
    current = torch.as_tensor(frequency_stats(frames)["rms"],dtype=torch.float64)
    ratio = current / target
    # Only excess energy is suppressed, never boost missing texture.
    max_cut = {"freq_anchor_h25":(.25,0), "freq_anchor_h50":(.50,0),
               "freq_anchor_midhigh":(.35,.15),"freq_anchor_midhigh_color":(.35,.15)}[mode]
    gain = 1-torch.tensor(max_cut,dtype=torch.float64)*((ratio-1.05)/.50).clamp(0,1)
    out = frames.detach().float().cpu().clone().clamp_(0,1)
    if bool((gain<1).any()):
        for chunk in out.split(1):
            hi,mid = _frequency_bands(chunk)
            delta = ((float(gain[0])-1)*hi+(float(gain[1])-1)*mid).squeeze(1).unsqueeze(-1)
            chunk.add_(delta).clamp_(0,1)
    if mode == "freq_anchor_midhigh_color":
        color = prepared_pixels(out,"color_anchor",anchor_stats=anchor_stats["rgb"])
        out.lerp_(color,.5)
    log(f"  Frequency Anchor {mode}: high/mid ratio {ratio.tolist()}, gain {gain.tolist()}")
    return out


def prepared_pixels(frames, mode, seed_key="", anchor_stats=None,log=lambda _:None):
    """Prepare a fresh CPU float32 copy, without altering a stored master."""
    if mode not in ("taper_noise","color_anchor")+FREQ_MODES+local.MODES:
        raise ValueError("Unsupported prepared pixel mode")
    if frames.ndim != 4 or frames.shape[-1] != 3 or not len(frames):
        raise ValueError("pi context: expected NHWC RGB frames")
    if not bool(torch.isfinite(frames).all()):
        raise ValueError("pi context: nonfinite RGB values")
    if mode in local.MODES:
        return local.correct(frames,mode,anchor_stats,log)[0]
    if mode in FREQ_MODES:
        return frequency_pixels(frames,mode,anchor_stats,log)
    if mode == "color_anchor" and anchor_stats is None:
        raise ValueError("pi Color Anchor: missing scene reference stats")
    out = frames.detach().to(device="cpu",dtype=torch.float32).clone().clamp_(0,1)
    if mode == "taper_noise":
        # Separate deterministic noise only for RGB context. The sampling noise
        # and audio are not touched. 0.45 -> 0.10 over the last three frames.
        seed = int.from_bytes(hashlib.sha256(str(seed_key).encode()).digest()[:8],"little") & ((1<<63)-1)
        gen = torch.Generator(device="cpu").manual_seed(seed)
        taper = min(3,len(out))
        alpha = torch.full((len(out),),.45)
        alpha[-taper:] = torch.linspace(.45,.10,taper+1)[1:]
        for i,a in enumerate(alpha):
            noise = (torch.randn(out[i].shape,generator=gen)*.25+.5).clamp_(0,1)
            out[i].lerp_(noise,float(a))
    else:
        mean,sd = rgb_stats(out)
        target_mean,target_sd = (torch.as_tensor(z).float().cpu() for z in anchor_stats)
        if target_mean.shape != (3,) or target_sd.shape != (3,) or not bool(torch.isfinite(target_mean).all() and torch.isfinite(target_sd).all()):
            raise ValueError("pi Color Anchor: invalid reference statistics")
        # Bounded partial correction of low-order RGB statistics: deliberately
        # not a face/skin detector, nor a correction of the delivered video.
        gain = (target_sd/sd).clamp(.85,1.15)
        shift = (target_mean-mean).clamp(-.08,.08)
        for f in out:
            corrected = ((f-mean)*gain+mean+shift).clamp_(0,1)
            f.lerp_(corrected,.5)
    return out


def history_size(previous_frames, overlap):
    available = int(previous_frames)-int(overlap)
    if available < 5:
        raise ValueError("pi History Anchor: need >=5 pixels before the overlap")
    return min(22,5+17*((available-5)//17))


def history_first_indices(previous_frames, overlap):
    """Lab timeline ablation: keep 17+5 overlap; anchor at the overlap start.

    Unlike WanGP's full native continuation, the target length and output
    assembly are unchanged. The history covers one complete 17-frame VAE
    clip and the boundary is one separately encoded still. No raw DWD rows.
    """
    start = int(previous_frames) - int(overlap)
    if overlap != 22 or start < 17 or start % 17:
        raise ValueError("History + First pilot needs one 22-frame overlap and an aligned preceding 17-frame clip")
    return start - 17, start


def history_first_guides(vae, frames, video, count, previous_frames):
    begin, start = history_first_indices(previous_frames, count)
    shape = recycle.overlap_shape(video, count)
    if len(frames) != previous_frames or tuple(frames.shape[1:]) != (shape[-2]*16,shape[-1]*16,3):
        raise ValueError("History + First: predecessor RGB count/canvas mismatch")
    pixels = frames[begin:start+1].detach().float().cpu().contiguous()
    if not bool(torch.isfinite(pixels).all()):
        raise ValueError("History + First: nonfinite RGB")
    pixels = (pixels.clamp(0,1)*255).round().div_(255)
    # Comfy's video VAE trims the last three tokens. Pad a complete
    # 17-frame clip with a separate five-frame tail, then keep exactly
    # its first five tokens. Encode the boundary still independently.
    history_rgb = torch.cat((pixels[:17], pixels[16:17].expand(5,-1,-1,-1)), dim=0)
    encoded = recycle.validate_tail(vae.encode(history_rgb), shape)
    hshape = (shape[0],shape[1],5,shape[-2],shape[-1])
    ashape = (shape[0],shape[1],1,shape[-2],shape[-1])
    return {"history":recycle.validate_tail(encoded[:,:,:5],hshape),
            "anchor":recycle.validate_tail(vae.encode(pixels[17:18]),ashape),
            "history_frames":17}


def history_first_audio(audio, previous_frames, overlap):
    begin,start = history_first_indices(previous_frames,overlap)
    a0,a1,a2 = [round(p/core.FPS*core.AUDIO_LATENT_FPS) for p in (begin,start,start+1)]
    if not isinstance(audio,torch.Tensor) or audio.ndim != 4 or audio.shape[-1] < a2 or a0 >= a1 or a1 >= a2:
        raise ValueError("History + First: invalid predecessor audio range")
    return [{"resolved_frame_index":-17,"audio_latent":audio[...,a0:a1].detach().float().cpu().clone()},
            {"resolved_frame_index":0,"audio_latent":audio[...,a1:a2].detach().float().cpu().clone()}]


def cached_context(directory,key,vae,video,count,previous_frames,mode,frames=None,
                   load_frames=None,anchor_key="",anchor_stats=None,log=lambda _:None):
    """Returns clean context fields for the handover, with an isolated disk cache."""
    if mode not in MODES[1:]:
        raise ValueError("pi context: invalid prepared mode")
    count,previous_frames = int(count),int(previous_frames)
    tail_shape = recycle.overlap_shape(video,count)
    history_frames = history_size(previous_frames,count) if mode == "history_anchor" else 17 if mode == "history_first" else 0
    if mode == "history_first": history_first_indices(previous_frames,count)
    if mode == wangp.MODE: wangp.bounds(previous_frames,count)
    if needs_scene_stats(mode) and (not anchor_key or anchor_stats is None):
        raise ValueError("pi Color Anchor: scene opener unavailable")
    tag = hashlib.sha256(f"{mode}|{count}|{history_frames}|{anchor_key}".encode()).hexdigest()[:20]
    path = Path(directory)/"cache"/("pi_wangp_window_v1" if mode == wangp.MODE else "pi_context_v3" if mode in local.MODES else "pi_context_v2" if mode in FREQ_MODES else "pi_context_v1")/str(key)/(tag+".pt")
    def checked(data):
        if mode == wangp.MODE:
            return {"pi_wangp":wangp.checked(data,tail_shape)}
        if mode == "history_first":
            if int(data["history_frames"]) != 17:
                raise ValueError("History + First: cached length mismatch")
            hshape = (tail_shape[0],tail_shape[1],5,tail_shape[-2],tail_shape[-1])
            ashape = (tail_shape[0],tail_shape[1],1,tail_shape[-2],tail_shape[-1])
            return {"pi_history":{"history":recycle.validate_tail(data["history"],hshape),
                                  "anchor":recycle.validate_tail(data["anchor"],ashape),"history_frames":17}}
        if mode == "history_anchor":
            if int(data["history_frames"]) != history_frames:
                raise ValueError("pi History Anchor: cached history length mismatch")
            history = recycle.validate_tail(data["history"],recycle.overlap_shape(video,history_frames))
            anchor = recycle.validate_tail(data["anchor"],recycle.overlap_shape(video,5))
            return {"pi_history":{"history":history,"anchor":anchor,"history_frames":history_frames}}
        return {"pi_rgb_tail":recycle.validate_tail(data["tail"],tail_shape)}
    if frames is None and path.is_file():
        try:
            cached_data = torch.load(path,map_location="cpu",weights_only=True)
            result = checked(cached_data)
            log(f"  pi Context {mode}: cache HIT ({count} px)")
            if mode in local.MODES:
                log("  Local Anchor cached "+json.dumps(cached_data["local_metrics"],separators=(",",":")))
            return result
        except (OSError,ValueError,RuntimeError,KeyError,EOFError):
            log(f"  pi Context {mode}: invalid cache; reconstruct from master")
    source = "raw generated RGB"
    if frames is None:
        frames = load_frames() if load_frames else None
        source = "saved RGB master"
    if frames is None:
        raise RuntimeError("pi context: predecessor master missing; regenerate predecessor")
    if not isinstance(frames,torch.Tensor) or frames.ndim != 4 or len(frames) != previous_frames or tuple(frames.shape[1:]) != (tail_shape[-2]*16,tail_shape[-1]*16,3):
        raise ValueError("pi context: predecessor RGB count/canvas mismatch")
    if mode == wangp.MODE:
        data = wangp.guides(vae,frames,video,count,previous_frames)
        log(f"  WanGP window: {source}; 17 history + boundary at predecessor frame {previous_frames-5}")
    elif mode == "history_first":
        data = history_first_guides(vae,frames,video,count,previous_frames)
        log(f"  pi History + First: {source}; 17 history pixels, 1 boundary still; Lab overlap retained")
    elif mode == "history_anchor":
        start = previous_frames-count
        history = recycle.clean_tail(vae,frames[start-history_frames:start],video,history_frames)
        anchor = recycle.clean_tail(vae,frames[start:start+5],video,5)
        data = {"history":history,"anchor":anchor,"history_frames":history_frames}
        log(f"  pi Context History Anchor: {source}; history {history_frames} px @ -{history_frames}; anchor 5 px @ 0")
    else:
        metrics = None
        if mode in local.MODES:
            pixels,metrics = local.correct(frames[-count:],mode,anchor_stats,log)
        else:
            pixels = prepared_pixels(frames[-count:],mode,f"{key}|{count}|{tag}",anchor_stats,log)
        data = {"tail":recycle.clean_tail(vae,pixels,video,count)}
        if metrics is not None: data["local_metrics"] = metrics
        log(f"  pi Context {mode}: {source} -> prepared RGB -> clean VAE {count} px; scene anchor {anchor_key or 'none'}")
    result = checked(data)
    atomic.save_torch(data,str(path))
    return result
