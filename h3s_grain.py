"""Optional DENO film grain, export-only. Uses registered DENO node, not copied code."""
import math
import json

def normalize(value):
    if not isinstance(value,dict) or value.get("enabled") is not True:
        return None
    def number(key,default,lo,hi):
        try:v=float(value.get(key,default))
        except (ValueError,TypeError):v=default
        if not math.isfinite(v):v=default
        return max(lo,min(hi,v))
    amount=round(number("amount",6,0,100),3)
    if amount==0:return None
    return {"enabled":True,"amount":amount,"grain_size":round(number("grain_size",1,.25,4),3),
            "roughness":round(number("roughness",.25,0,1),3),"tone_weighted":value.get("tone_weighted") is not False,
            "temporal_mode":"fixed" if value.get("temporal_mode")=="fixed" else "changing",
            "seed":int(number("seed",2026100701,0,2147483647)),
            "grain_scale_mode":"resolution" if value.get("grain_scale_mode")=="resolution" else "pixels"}

def tag(config):
    cfg=normalize(config)
    return "|deno-grain-v1:"+json.dumps(cfg,sort_keys=True,separators=(",",":")) if cfg else ""

def node():
    import nodes
    cls=nodes.NODE_CLASS_MAPPINGS.get("DenoFilmGrain")
    if cls is None or not callable(getattr(cls,"apply",None)):
        raise RuntimeError("Film Grain requires DenoFilmGrain from comfyui-deno-custom-nodes")
    return cls()

def apply(frames,config,frame_offset=0):
    cfg=normalize(config)
    if cfg is None or len(frames)==0:return frames
    import torch
    # Keep source take frames immutable, process a bounded CPU group.
    result=node().apply(frames,**cfg,frame_offset=int(frame_offset),processing_batch_size=1)
    if not isinstance(result,(tuple,list)) or not result or not isinstance(result[0],torch.Tensor) or result[0].shape!=frames.shape:
        raise RuntimeError("DENO Film Grain returned invalid frames")
    return result[0]

def apply_all(frames,config,chunk=4,frame_offset=0):
    cfg=normalize(config)
    if cfg is None:return frames
    import torch
    out=torch.empty(tuple(frames.shape),dtype=frames.dtype,device="cpu")
    for start in range(0,len(frames),chunk):
        out[start:start+chunk]=apply(frames[start:start+chunk],cfg,frame_offset+start)
    return out
