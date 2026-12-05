"""Test-only pi-Flow continuation variants. Original Native module is read-only.
DWD: accepted RGB tail -> regular VAE encoder -> hard native mask or hidden guide.
Non-DWD: ordinary latent tail. DWD pixels are obtained before latent restoration.
"""
import torch
from . import h3s_native_continue as native

MODES=("lf_pi_protected","lf_pi_guide")
require_native=native.require_native
prepare=native.prepare
restore=native.restore

def validate_settings(s):
    if s.get("continuation_method") not in MODES or s.get("piflow_steps") not in (2,4):
        raise ValueError("Native pi pilot requires its separate mode and pi2/4")
    if s.get("final_mode")!="full" or s.get("quality")!="final" or s.get("sampler")!="euler" or float(s.get("cfg",1))!=1:
        raise ValueError("Native pi pilot requires single-pass final Euler/CFG1")
    if bool(s.get("piflow_reencode_overlap")) == bool(s.get("pi_nondwd")):
        raise ValueError("DWD requires clean RGB/VAE overlap; Non-DWD requires latent overlap")
    if (s.get("pi_context_prepare","off")!="off" or s.get("pi_masked_hold") or s.get("pi_hold_denoise")
        or s.get("pi_dynamic_mask") or s.get("pi_scene_ref") or s.get("pi_audio_guide_only")
        or s.get("motion_decode_context") or s.get("motion_disk_decode") or s.get("self_anchor_voice")
        or s.get("segmented_refine")):
        raise ValueError("Native pi pilot excludes all old pi/context experiments")
    native.validate(dict(s,piflow_steps=0),"full",None,None,False,"t2v")

def validate(s,kind,init,guide,control,kf):
    validate_settings(s)
    if kind!="full":
        raise ValueError("Native pi pilot is single pass only")
    native.validate(dict(s,piflow_steps=0),kind,init,guide,control,kf)

def validate_overlap(count,prev):
    if count<22 or (count-5)%17 or prev is None:
        raise ValueError("Native pi pilot requires >=22 aligned overlap frames and a predecessor")

def rgb_tail(frames,count):
    if not isinstance(frames,torch.Tensor) or frames.ndim!=4 or len(frames)<count or frames.shape[-1]!=3:
        raise RuntimeError("Native pi: missing or invalid accepted DWD RGB tail")
    tail=frames[-count:].detach().float().cpu().contiguous().clone()
    if not torch.isfinite(tail).all():
        raise RuntimeError("Native pi: nonfinite RGB tail")
    return tail

def restore_pixels(pixels,tail,count):
    if not isinstance(pixels,torch.Tensor) or pixels.ndim!=4 or len(pixels)<=count or tuple(tail.shape)!=(count,*pixels.shape[1:]):
        raise RuntimeError("Native pi: DWD pixel prefix geometry mismatch")
    out=pixels.detach().float().cpu().clone()
    out[:count]=tail
    if not torch.equal(out[:count],tail):
        raise RuntimeError("Native pi: RGB guard failed")
    return out
