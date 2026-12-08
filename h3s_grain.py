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

# The RNG stays NumPy PCG64, matching the registered DENO implementation.
# Only the pixel-mode Gaussian/normalisation/tone arithmetic moves to CUDA.
# Resolution mode retains DENO's precise Pillow Lanczos resampling.
def _cpu_apply(frames,cfg,offset,batch=4):
    import torch
    result=node().apply(frames,**cfg,frame_offset=int(offset),processing_batch_size=min(batch,len(frames)))
    if not isinstance(result,(tuple,list)) or not result or not isinstance(result[0],torch.Tensor) or result[0].shape!=frames.shape:
        raise RuntimeError("DENO Film Grain returned invalid frames")
    return result[0]

def _blur_field(field,sigma):
    import torch
    radius=int(4.0*sigma+0.5)
    if not radius:return field
    weights=[math.exp(-0.5*(i/sigma)**2) for i in range(-radius,radius+1)]
    total=sum(weights);weights=[w/total for w in weights]
    for axis in (1,2):
        n=field.shape[axis]
        # SciPy mode=reflect is half-sample symmetric, including the edge.
        idx=torch.arange(-radius,n+radius,device=field.device).remainder(2*n)
        idx=torch.where(idx<n,idx,2*n-1-idx)
        pad=field.index_select(axis,idx)
        out=torch.zeros_like(field)
        for k,w in enumerate(weights):
            out.add_(pad.narrow(axis,k,n),alpha=w)
        field=out
    return field

def _std_normalize(field,center=False):
    if center:field.sub_(field.mean(dim=(1,2),keepdim=True))
    std=field.std(dim=(1,2),unbiased=False,keepdim=True)
    return field.div_(std.clamp_min(1e-8)).mul_(std>1e-8)

def _pixel_batch(frames,cfg,offset,device):
    import numpy as np
    import torch
    from concurrent.futures import ThreadPoolExecutor
    n,h,w,c=frames.shape
    changing=cfg["temporal_mode"]=="changing"
    count=n if changing else 1
    def random_fields(i):
        rng=np.random.default_rng((cfg["seed"]+offset+i)&((1<<64)-1) if changing else cfg["seed"])
        return (rng.standard_normal((h,w),dtype=np.float32),rng.standard_normal((h,w),dtype=np.float32))
    with ThreadPoolExecutor(max_workers=min(4,count)) as pool:
        fields=list(pool.map(random_fields,range(count)))
    with torch.no_grad():
        fine=torch.from_numpy(np.stack([v[0] for v in fields])).to(device)
        coarse=torch.from_numpy(np.stack([v[1] for v in fields])).to(device)
        del fields
        fine=_std_normalize(_blur_field(fine,0.45*cfg["grain_size"]))
        coarse=_std_normalize(_blur_field(coarse,1.15*cfg["grain_size"]))
        fine.mul_(1-cfg["roughness"]).add_(coarse,alpha=cfg["roughness"]);del coarse
        noise=_std_normalize(fine.div_(2.4).tanh_().mul_(2.4),center=True)
        x=frames.detach().to(device=device,dtype=torch.float32)
        if not bool(torch.isfinite(x).all()):
            raise ValueError("Film Grain requires finite image values; found NaN or infinity.")
        if cfg["tone_weighted"]:
            lum=(x[...,0]*0.2126+x[...,1]*0.7152+x[...,2]*0.0722).clamp_(0,1)
            weight=((1-lum)*lum*4).sqrt_()*(1.1-0.6*lum)
            noise=noise*weight
        rgb=(x[...,:3]+noise[...,None]*(cfg["amount"]/255.0)).clamp_(0,1)
        if c==4:rgb=torch.cat((rgb,x[...,3:]),dim=-1)
        return rgb.to(device="cpu",dtype=frames.dtype)

class Processor:
    """One bounded export session, with a CPU fallback and no model eviction."""
    def __init__(self,config,device=None,log=print):
        self.cfg=normalize(config);self.log=log;self.reported=None
        self.device=device
        if device is None and self.cfg and self.cfg["grain_scale_mode"]=="pixels":
            try:
                from comfy import model_management as mm
                self.device=mm.get_torch_device()
            except (ImportError,RuntimeError,AttributeError):pass
    def _announce(self,label):
        if self.reported!=label:
            self.reported=label
            self.log("Film Grain: "+label)
    def apply(self,frames,frame_offset=0):
        cfg=self.cfg
        if cfg is None or len(frames)==0:return frames
        import torch
        if (self.device is not None and torch.device(self.device).type=="cuda"
                and cfg["grain_scale_mode"]=="pixels" and frames.dtype==torch.float32
                and frames.ndim==4 and frames.shape[-1] in (3,4)):
            # An 8-frame batch fits in a modest bounded workspace. Never take
            # memory from another model or allocate a full film on GPU.
            output=torch.empty_like(frames,device="cpu")
            for start in range(0,len(frames),8):
                chunk=frames[start:start+8]
                free,_=torch.cuda.mem_get_info(self.device)
                needed=chunk.shape[0]*chunk.shape[1]*chunk.shape[2]*4*22+512*1024**2
                if free<needed:
                    self._announce("DENO CPU x4 (CUDA memory reserve)")
                    output[start:start+len(chunk)]=_cpu_apply(chunk,cfg,frame_offset+start)
                    continue
                try:
                    self._announce("CUDA x8 (DENO-compatible pixel grain)")
                    output[start:start+len(chunk)]=_pixel_batch(chunk,cfg,int(frame_offset)+start,self.device)
                except torch.cuda.OutOfMemoryError:
                    self.device=None
                    self._announce("DENO CPU x4 (CUDA OOM fallback)")
                    # Recompute the same frame seeds on CPU; never skip grain.
                    output[start:]=_cpu_apply(frames[start:],cfg,frame_offset+start)
                    break
            return output
        self._announce("DENO CPU x4")
        return _cpu_apply(frames,cfg,frame_offset)

def apply(frames,config,frame_offset=0):
    return Processor(config).apply(frames,frame_offset)

def apply_all(frames,config,chunk=4,frame_offset=0):
    cfg=normalize(config)
    if cfg is None:return frames
    import torch
    out=torch.empty(tuple(frames.shape),dtype=frames.dtype,device="cpu")
    for start in range(0,len(frames),chunk):
        out[start:start+chunk]=apply(frames[start:start+chunk],cfg,frame_offset+start)
    return out
