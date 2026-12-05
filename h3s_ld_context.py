"""Experimental LD Motion Context, adapted from the local H3Studio-LD v4.0.1.
Only separate conditioning rows are carried. No previous target video or audio is pasted.
Shifted context and bounded scene statistics are Lab experiments, not LD's original algorithm.
"""
import torch
from . import h3s_core as core

def validate(s):
    mode=s.get("ld_context","off")
    independent=bool(s.get("ld_refine_independent"))
    if mode not in ("off","native","shifted"):
        raise ValueError("Unknown LD Motion Context mode")
    if mode=="off" and not independent:
        return
    if s.get("continuation_method")!="overlap" or s.get("lock_overlap",True):
        raise ValueError("LD pilot requires Overlap without Lock Overlap")
    if (s.get("final_mode")=="luna" or s.get("draft_from_final") or s.get("chain_tiled")
            or s.get("motion_masked_hold") or s.get("motion_drop") or s.get("motion_sparse_after")
            or s.get("motion_decode_context") or s.get("continuity_ref") or s.get("self_anchor_voice")
            or s.get("pi_context_prepare","off")!="off" or s.get("piflow_reencode_overlap")
            or s.get("pi_scene_ref") or s.get("pi_dynamic_mask") or s.get("pi_audio_guide_only")
            or s.get("latent_norm","off")!="off" or s.get("anchor") or s.get("video_ramp_frames")):
        raise ValueError("LD pilot: incompatible continuation/normalization options; disable them")
    if mode!="off" and not s.get("audio_seam_lock",True):
        raise ValueError("LD pilot requires audio_seam_lock (audio conditioning only)")
    if independent and s.get("final_mode")!="refine":
        raise ValueError("LD independent second pass requires final_mode=refine")

def validate_project(project, items):
    s=project["settings"]
    validate(s)
    if s.get("ld_context","off")=="off" and not s.get("ld_refine_independent"):
        return
    for i,it in enumerate(items):
        seg=project["segments"][i]
        if (seg.get("source") or seg.get("freeze") or seg.get("pin") or seg.get("cards")
                or core.kf_mode(project,seg)!="t2v" or core.control_window(project,it)):
            raise ValueError("LD pilot supports ordinary Ref2VA segments without footage, pins, cards or ControlNet")
        if s.get("ld_context")=="shifted" and it["overlap"]:
            n=core.latent_t(it["overlap"])
            total=core.latent_t(items[i-1]["frames"])
            if total-n-5*int(s["ld_shift_blocks"])<0:
                raise ValueError("LD shifted context: predecessor too short for requested shift")

def refine_predecessor(s,previous):
    return None if s.get("ld_refine_independent") else previous

def stats(video):
    if video.ndim!=5 or not torch.isfinite(video).all():
        raise ValueError("LD context: invalid scene latent")
    v=video.detach().float()
    return (v.mean(dim=(0,2,3,4),keepdim=True).cpu(),
            v.std(dim=(0,2,3,4),keepdim=True,unbiased=False).clamp_min(.02).cpu())

def anchored(video, reference, strength):
    if not strength:
        return video
    if reference is None:
        raise ValueError("LD context: missing scene anchor")
    v=video.float()
    m,d=stats(v)
    rm,rd=(x.to(v) for x in reference)
    m,d=m.to(v),d.to(v)
    gain=(rd/d).clamp(.85,1.15)
    shift=(rm-m).clamp(-.08,.08)
    return (v+float(strength)*((v-m)*(gain-1)+shift)).to(video.dtype)

def video_guides(video, target, overlap, shift_blocks=0, reference=None, strength=0.):
    if video.ndim!=5 or target.ndim!=5 or video.shape[:2]!=target.shape[:2] or video.shape[-2:]!=target.shape[-2:]:
        raise ValueError("LD Motion Context: source/target geometry mismatch")
    n=core.latent_t(overlap)
    if core.frames_for_latent(n)!=overlap or n>=target.shape[2]:
        raise ValueError("LD Motion Context: invalid overlap grid")
    start=video.shape[2]-n-5*int(shift_blocks)
    if start<0 or start%5:
        raise ValueError("LD Motion Context: shifted window is out of phase or unavailable")
    run=anchored(video[:,:,start:start+n],reference,strength)
    pos=-17*int(shift_blocks)
    out=[{"resolved_frame_index":pos+core.frames_for_latent(k),"latent":run[:,:,k:k+1].clone()} for k in range(n)]
    if shift_blocks:
        # Keep a 5-pixel-frame seam anchor at its real timeline position.
        recent=anchored(video[:,:,-2:],reference,strength)
        out.extend({"resolved_frame_index":overlap-5+core.frames_for_latent(k),"latent":recent[:,:,k:k+1].clone()} for k in range(2))
    return out

def audio_guide(video,audio,overlap,frames):
    if audio.ndim!=4 or audio.shape[-1]<1:
        raise ValueError("LD Motion Context: missing AV audio")
    n=min(audio.shape[-1],round(int(frames)*core.AUDIO_LATENT_FPS/core.FPS))
    if n<1:
        return None
    scale=core.AUDIO_LATENT_FPS/core.FPS
    end=round(overlap*scale)
    overhang=audio.shape[-1]-core.frames_for_latent(video.shape[2])*scale
    if abs(overhang)>.5:
        raise ValueError("LD Motion Context: unexpected source audio grid")
    end=round(overlap*scale+overhang)
    return {"resolved_frame_index":(end-n)/scale,"audio_latent":audio[...,-n:].clone()}
