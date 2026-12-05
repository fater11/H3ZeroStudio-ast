"""Frozen scene-opening RGB palette for ordinary and segmented generation.
No spatial mixing, no AV latent changes. Independent cached stats per pass.
"""
from pathlib import Path
import re
import torch
from . import h3s_atomic

def scene_start(items,index):
    while index>0 and items[index]["link"]=="extend":
        index-=1
    return index

def cache_path(directory,stage,key):
    if stage not in ("draft","refine","full") or not re.fullmatch(r"[a-zA-Z0-9_-]+",str(key)):
        raise ValueError("Invalid palette cache identity")
    return Path(directory)/"cache"/"scene_palette_v1"/(stage+"_"+str(key)+".pt")

def capture(frames):
    if frames.ndim!=4 or frames.shape[-1]!=3 or not len(frames):
        raise ValueError("Expected RGB frames [F,H,W,3]")
    # Sparse spatial sample, ALL frames. Small bounded CPU scratch.
    pixels=frames[:,::8,::8,:].float()
    mean=pixels.mean((0,1,2))
    std=pixels.std((0,1,2),unbiased=False).clamp_min(1e-5)
    return {"mean":mean.cpu(),"std":std.cpu()}

def save(path,stats):
    h3s_atomic.save_torch(stats,str(path))

def load(path):
    if not Path(path).is_file():return None
    try:
        stats=torch.load(str(path),map_location="cpu",weights_only=True)
        for k in ("mean","std"):
            if stats[k].shape!=(3,) or not torch.isfinite(stats[k]).all():return None
        if (stats["std"]<=0).any():return None
        return stats
    except (OSError,ValueError,RuntimeError,KeyError,TypeError):
        return None

def correct(frames,ref,strength=.5):
    strength=float(strength)
    if strength<=0:return frames
    current=capture(frames)
    mean=current["mean"].to(frames)
    # Bound correction to avoid clipping on natural exposure/content changes.
    gain=(ref["std"].to(frames)/current["std"].to(frames)).clamp(.8,1.25)
    offset=(ref["mean"].to(frames)-mean).clamp(-.12,.12)
    out=torch.empty_like(frames)
    for i in range(0,len(frames),8):
        x=frames[i:i+8]
        out[i:i+8]=(x+strength*((x-mean)*(gain-1)+offset)).clamp(0,1)
    return out
