"""Experimental WanGP-inspired history window, keeping the Lab montage grid.

History/first conditions are separated from the fresh DWD target. This is not
a full WanGP port: Lab still discards 22 overlapping pixels in assembly, so
the previous window's last four pixels are not replaced in the final montage.
No external model or manually prepared reference. Never ordinary-VAE decode
the mixed checkpoint (clean history rows + raw DWD target rows).
"""
import copy
import torch
from . import h3s_core as core, h3s_pi_recycle as recycle

MODE = "wangp_history_window"
HISTORY = 17
OVERLAP = 22

def bounds(previous_frames, overlap, target_frames=None):
    if overlap != OVERLAP or previous_frames < 39 or (previous_frames-5)%17:
        raise ValueError("WanGP window pilot requires aligned 22px overlap")
    start=previous_frames-overlap
    anchor=start+HISTORY
    if anchor%17 or anchor+5 != previous_frames:
        raise ValueError("WanGP window: predecessor boundary not aligned")
    if target_frames is not None and (target_frames<39 or (target_frames-5)%17):
        raise ValueError("WanGP window: target not aligned")
    return start,anchor

def guides(vae,frames,video,count,previous_frames):
    start,anchor=bounds(previous_frames,count)
    shape=recycle.overlap_shape(video,count)
    if frames.ndim!=4 or len(frames)!=previous_frames or tuple(frames.shape[1:])!=(shape[-2]*16,shape[-1]*16,3):
        raise ValueError("WanGP window: invalid predecessor RGB")
    pixels=frames[start:].detach().float().cpu().contiguous()
    if not bool(torch.isfinite(pixels).all()):
        raise ValueError("WanGP window: nonfinite RGB")
    rgb=(pixels.clamp(0,1)*255).round().to(torch.uint8)
    clean=rgb.float()/255
    z=recycle.validate_tail(vae.encode(clean),shape)
    hshape=(shape[0],shape[1],5,*shape[-2:])
    ashape=(shape[0],shape[1],1,*shape[-2:])
    return {"history":recycle.validate_tail(z[:,:,:5],hshape),
            "anchor":recycle.validate_tail(vae.encode(clean[17:18]),ashape),
            "history_frames":17,"prefix_rgb":rgb[:17].clone()}

def checked(data,tail_shape):
    if data["history_frames"]!=17:
        raise ValueError("WanGP window: invalid history length")
    prefix=data["prefix_rgb"]
    if prefix.dtype!=torch.uint8 or tuple(prefix.shape)!=(17,tail_shape[-2]*16,tail_shape[-1]*16,3):
        raise ValueError("WanGP window: invalid RGB prefix")
    hshape=(tail_shape[0],tail_shape[1],5,*tail_shape[-2:])
    ashape=(tail_shape[0],tail_shape[1],1,*tail_shape[-2:])
    return {"history_frames":17,"history":recycle.validate_tail(data["history"],hshape),
            "anchor":recycle.validate_tail(data["anchor"],ashape),"prefix_rgb":prefix.cpu().contiguous()}

def window(item, previous_frames, audio, data):
    start,anchor=bounds(previous_frames,item["overlap"],item["frames"])
    n=item["frames"]-17
    t=core.latent_t(n);a=core.audio_len(n)
    prefix_audio=item["audio_t"]-a
    at=core.audio_len(anchor)
    end=core.audio_len(anchor+1)
    if prefix_audio<=0 or at<prefix_audio or end<=at or audio.ndim!=4 or audio.shape[-1]<end:
        raise ValueError("WanGP window: audio history out of range")
    ah=audio[...,at-prefix_audio:at].detach().float().cpu().clone()
    af=audio[...,at:end].detach().float().cpu().clone()
    kfs=[{"resolved_frame_index":-17,"latent":data["history"].clone()},
         {"resolved_frame_index":0,"latent":data["anchor"].clone()},
         {"resolved_frame_index":-17,"audio_latent":ah},
         {"resolved_frame_index":0,"audio_latent":af}]
    return {"frames":n,"latent_t":t,"audio_t":a,"noise_start":item["start"]+17,
            "audio_prefix":ah,"keyframes":kfs,"data":data}

def restore(win,pixels,v,a,item):
    data=win["data"]
    if len(pixels)!=win["frames"] or v.shape[2]!=win["latent_t"] or a.shape[-1]!=win["audio_t"]:
        raise RuntimeError("WanGP window: unexpected DWD target shape")
    frames=torch.cat((data["prefix_rgb"].float()/255,pixels.float().cpu()),0)
    vv=torch.cat((data["history"],v.float().cpu()),2)
    aa=torch.cat((win["audio_prefix"],a.float().cpu()),-1)
    if len(frames)!=item["frames"] or vv.shape[2]!=item["latent_t"] or aa.shape[-1]!=item["audio_t"]:
        raise RuntimeError("WanGP window: reconstructed take shape mismatch")
    return frames,vv,aa

def shifted_layout(layout):
    # The existing Comfy layout uses negative relative keyframe positions and
    # a target origin immediately after refs. Move history/first/target after
    # refs, leaving text and reference positions intact, as in WanGP.
    if not hasattr(layout,"segments") or not hasattr(layout,"position_ids"):
        raise RuntimeError("WanGP window: missing packed layout")
    out=copy.copy(layout)
    out.position_ids=layout.position_ids.clone()
    kinds=[k for _,_,k in layout.segments]
    if kinds.count("cond")!=2 or kinds.count("cond_audio")!=2 or kinds.count("video")!=1:
        raise RuntimeError("WanGP window: unexpected condition roles")
    for start,end,kind in layout.segments:
        if kind in ("cond","cond_audio","audio","video"):
            out.position_ids[start:end,0]+=17*5/3
    return out

class LayoutHook:
    def __init__(self,log):
        self.log=log;self.original=None;self.shifted=None;self.calls=0
    def apply(self,executor,*args,**kwargs):
        payload=kwargs.get("minimax_payload")
        if not isinstance(payload,dict) or payload.get("layout") is None:
            raise RuntimeError("WanGP window: minimax payload/layout not found")
        layout=payload["layout"]
        if layout is not self.original:
            self.original=layout;self.shifted=shifted_layout(layout)
        kwargs["minimax_payload"]=dict(payload,layout=self.shifted)
        self.calls+=1
        if self.calls==1:self.log("  WanGP window: target and history position shift verified")
        return executor(*args,**kwargs)
    def verify(self):
        if not self.calls:raise RuntimeError("WanGP window: layout hook did not execute")

def install(model,log):
    from comfy.patcher_extension import WrappersMP
    model=model.clone();hook=LayoutHook(log)
    model.add_wrapper_with_key(WrappersMP.APPLY_MODEL,"h3zs_wangp_history_v1",hook.apply)
    return model,hook
