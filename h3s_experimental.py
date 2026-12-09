"""Opt-in upstream adapters. No downloads/imports/patches during normal startup."""
from pathlib import Path
import hashlib
import importlib
import sys
import types
import subprocess

STEPPENAME = "steppe_h3_video_259M_4step.safetensors"
STEPPE_DIRECT = STEPPENAME + "::direct"
STEPPE_REV = "42e290d3c7d11fe8fec4f3a74e5493027f5e7542"
ULTRA_REV = "f3eab37914d54842536843c2c4f509633d6dffcd"
WEIGHTS = {
    "Steppe": ("TensorForger/Steppe-H3-Video", "0a66a15bbbf78fccf71760bfbf877f4a55c7405b", STEPPENAME, 519826696, "1cf8f2460b16106a50d7d87d0640bc1f5e0c6a74612ce6e9a2f11dada689d31c"),
    "UltraFrame": ("Relic-Studios/DWD-UltraFrame", "d4f51936b78ff73c3509d5bde561562fc192fa4a", "DWD_Ultraframe.safetensors", 2736748824, "037677e5c852617980ff188f781745bac0bd95de836ab8dd8884032451167bda")
}
REPOS = {"Steppe": ("https://github.com/tensorforger/ComfyUI-Steppe.git",STEPPE_REV),
         "UltraFrame": ("https://github.com/Relic-Studios/ComfyUI-DWD-UltraFrame.git",ULTRA_REV)}

def home():
    import folder_paths
    return Path(folder_paths.models_dir)/"h3lab_experimental"

def is_steppe(name):
    return name in (STEPPENAME, STEPPE_DIRECT)

def ready(name):
    repo, rev = REPOS[name]
    f=home()/name/WEIGHTS[name][2]
    marker=home()/name/"VERIFIED.json"
    try:
        import json
        m=json.loads(marker.read_text(encoding="utf8"))
        st=f.stat()
        return (m.get("commit")==rev and m.get("sha256")==WEIGHTS[name][4]
                and st.st_size==WEIGHTS[name][3] and m.get("mtime_ns")==st.st_mtime_ns
                and (home()/name/"source"/".git").is_dir())
    except (OSError,ValueError,TypeError):
        return False

def options():
    return [STEPPENAME] if ready("Steppe") else []

def tag(name):
    if not is_steppe(name):raise ValueError("Not a Steppe mode")
    if not ready("Steppe"):raise RuntimeError("Steppe is not installed; run h3s_experimental.py --install Steppe")
    from importlib.metadata import version,PackageNotFoundError
    try: flash=version("flash-attn")
    except PackageNotFoundError: flash="missing"
    return "steppe-spatial-flash-v2:"+flash+":"+STEPPE_REV+":"+WEIGHTS["Steppe"][4]+(":direct" if name==STEPPE_DIRECT else ":refine")

def exact_attention(q,k,v,attn_mask=None,dropout_p=0.0,is_causal=False,**kwargs):
    """Bounded, exact dense attention for Steppe's mask-free windows. Never calls SDPA/SOL."""
    import torch
    if attn_mask is not None or dropout_p or is_causal or kwargs:
        raise ValueError("Unexpected Steppe attention arguments")
    if q.ndim!=4 or k.ndim!=4 or v.shape!=k.shape or q.shape[:2]!=k.shape[:2] or q.shape[-1]!=k.shape[-1]:
        raise ValueError("Unexpected Steppe QKV shape")
    # FP32 scores and softmax for stable BF16 inference. Bound temporary score
    # tensors even for long spatiotemporal windows (not a sparse approximation).
    b,h,n,d=q.shape
    m=k.shape[-2]
    q=q.reshape(b*h,n,d);k=k.reshape(b*h,m,d);v=v.reshape(b*h,m,d)
    out=torch.empty_like(q)
    batch=max(1,min(b*h,(32*1024**2)//max(4*m*min(n,64),1)))
    for a in range(0,b*h,batch):
        z=min(b*h,a+batch)
        kt=k[a:z].float().transpose(1,2).contiguous()
        vf=v[a:z].float()
        rows=max(1,min(n,(32*1024**2)//max(4*(z-a)*m,1)))
        for start in range(0,n,rows):
            end=min(n,start+rows)
            scores=torch.bmm(q[a:z,start:end].float(),kt).mul_(d**-0.5)
            out[a:z,start:end]=torch.bmm(scores.softmax(-1),vf).to(out.dtype)
    return out.reshape(b,h,n,d)

def steppe_attention(q,k,v,attn_mask=None,dropout_p=0.0,is_causal=False,**kwargs):
    if not q.is_cuda:
        return exact_attention(q,k,v,attn_mask,dropout_p,is_causal,**kwargs)
    if attn_mask is not None or dropout_p or is_causal or kwargs:
        raise ValueError("Unexpected Steppe attention arguments")
    # Explicit external FlashAttention kernel. No global Torch patch or SDPA fallback.
    from flash_attn import flash_attn_func
    out=flash_attn_func(q.transpose(1,2).contiguous(),k.transpose(1,2).contiguous(),
                       v.transpose(1,2).contiguous(),dropout_p=0.0,causal=False)
    return out.transpose(1,2).contiguous()


class _Functional:
    """Only the isolated upstream H3 transformer sees this proxy."""
    def __init__(self, base):self.base=base
    def __getattr__(self,key):
        return steppe_attention if key=="scaled_dot_product_attention" else getattr(self.base,key)

def _source(name):
    if not ready(name):raise RuntimeError(name+" weights/source not installed")
    p=home()/name/"source"
    rev=subprocess.check_output(["git","-C",str(p),"rev-parse","HEAD"],text=True).strip()
    if rev!=REPOS[name][1] or subprocess.check_output(["git","-C",str(p),"status","--porcelain","--untracked-files=no"],text=True).strip():
        raise RuntimeError(name+" source differs from the verified revision")
    return p

def _steppe_modules():
    p=_source("Steppe")
    package="_h3lab_steppe_"+STEPPE_REV[:8]
    if package not in sys.modules:
        # Do not execute the upstream top-level node registration.
        mod=types.ModuleType(package);mod.__path__=[str(p)];mod.__package__=package
        sys.modules[package]=mod
    transformer=importlib.import_module(package+".steppe.h3_video_transformer")
    if not isinstance(transformer.functional,_Functional):
        transformer.functional=_Functional(transformer.functional)
    return (importlib.import_module(package+".steppe.model"),
            importlib.import_module(package+".steppe.sampling"),transformer)

def steppe_upscale(v,w,h,name=STEPPENAME,seed=0,steps=4,progress=None):
    import torch
    import comfy.model_management as mm
    from . import h3s_upscale as up
    tag(name)
    if v.ndim!=5 or v.shape[1]!=24 or (h//16,w//16)!=(v.shape[-2]*2,v.shape[-1]*2) or h%32 or w%32:
        raise ValueError("Steppe requires 24-channel H3 video latents and an exact spatial 2x target (no FPS change)")
    if not 1<=int(steps)<=4:raise ValueError("Steppe distilled steps must be 1..4")
    model,sampling,transformer=_steppe_modules()
    device=mm.get_torch_device()
    if device.type!="cuda":raise RuntimeError("Steppe experimental mode requires CUDA")
    path=home()/"Steppe"/STEPPENAME
    up.handoff("unload H3 -> Steppe")
    obj=None
    try:
        obj=model.load_upscaler_file(str(path),torch.bfloat16)
        if not isinstance(obj.model,transformer.H3VideoUpscalerTransformer):
            raise RuntimeError("Wrong Steppe model architecture")
        obj.model.tiling="auto"
        obj.model.free_memory=mm.get_free_memory
        obj.model.to(device)
        settings=sampling.UpscaleSettings(spatial=True,temporal=False,steps=int(steps),seed=int(seed),hff=-1.0,guidance=1.0)
        from flash_attn import flash_attn_func
        done=0
        def on_pass():
            nonlocal done
            mm.throw_exception_if_processing_interrupted()
            if progress is not None:progress(done,int(steps))
            done+=1
        with torch.inference_mode():
            result=obj.upscale(v, obj.resolve_settings(settings), device, on_pass)
        if result.shape!=(*v.shape[:-2],h//16,w//16) or not torch.isfinite(result).all():
            raise RuntimeError("Steppe returned invalid H3 latents")
        return result.float().cpu()
    finally:
        if obj is not None:
            obj.model.to("cpu")
        del obj
        up.handoff("unload Steppe -> H3")

def install(name):
    import json,os,requests,shutil
    repo,rev=REPOS[name]
    hf,hfrev,filename,size,sha=WEIGHTS[name]
    dst=home()/name;dst.mkdir(parents=True,exist_ok=True)
    src=dst/"source"
    if not src.exists():
        subprocess.run(["git","clone","--depth","1","--no-checkout",repo,str(src)],check=True,timeout=240)
        subprocess.run(["git","-C",str(src),"checkout","--detach",rev],check=True)
    actual=subprocess.check_output(["git","-C",str(src),"rev-parse","HEAD"],text=True).strip()
    if actual!=rev:raise RuntimeError("Unexpected upstream source revision")
    target=dst/filename
    if not target.exists():
        if shutil.disk_usage(dst).free < size+4*1024**3:raise RuntimeError("Insufficient disk space")
        temp=dst/(filename+".part")
        digest=hashlib.sha256();count=0
        with requests.get(f"https://huggingface.co/{hf}/resolve/{hfrev}/{filename}",stream=True,timeout=(15,120)) as response:
            response.raise_for_status()
            with temp.open("wb") as stream:
                for chunk in response.iter_content(chunk_size=4*1024*1024):
                    stream.write(chunk);digest.update(chunk);count+=len(chunk)
                    if count>size:raise RuntimeError("Unexpected weight size")
            if count!=size or digest.hexdigest()!=sha:raise RuntimeError("Weight integrity check failed")
        os.replace(temp,target)
    with target.open("rb") as f:
        digest=hashlib.file_digest(f,"sha256").hexdigest()
    if target.stat().st_size!=size or digest!=sha:raise RuntimeError("Weight integrity check failed")
    (dst/"VERIFIED.json").write_text(json.dumps({"commit":rev,"sha256":sha,"mtime_ns":target.stat().st_mtime_ns},indent=2),encoding="utf8")
    print("VERIFIED",name,target,size,sha,flush=True)

if __name__=="__main__":
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument("--install",choices=list(REPOS),required=True)
    args=parser.parse_args()
    # Standalone from custom_nodes/H3ZeroStudio-Lab.
    sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
    install(args.install)
