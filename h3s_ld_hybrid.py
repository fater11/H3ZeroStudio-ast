"""Isolated native LD Hybrid AV / Sound First experiment.
Uses the already registered bundled H3Studio-LD engine; never imports a second
copy of its pack or silently falls back to chain. No production timeline cache.
"""
import importlib
import importlib.machinery
import hashlib
import json
from pathlib import Path
import sys
import time
import types

def window_spec(frames, overlap, segments, width, height):
    frames,overlap,segments,width,height=map(int,(frames,overlap,segments,width,height))
    if not (2<=segments<=8 and 22<=frames<=192 and frames%17==5
            and overlap>=5 and overlap%17==5 and frames-overlap>=17):
        raise ValueError("Hybrid probe: use 2-8 windows on 17k+5 grid, stride >=17")
    if min(width,height)<64 or width%32 or height%32 or width*height>1_300_000:
        raise ValueError("Hybrid probe: canvas must be divisible by 32, <=1.3MP")
    total=frames+(segments-1)*(frames-overlap)
    if total>1024:
        raise ValueError("Hybrid probe: max 1024 total frames")
    return [frames]*segments,total

def _isolated_vendor():
    # The installed LD directory is a runtime dependency, not copied into Lab.
    # Load only its source modules, without executing LD's package initializers
    # (which register routes, bootstrap downloads and install UI hooks).
    root=Path(__file__).resolve().parent.parent/"H3Studio-LD"/"vendor"
    for rel in ("h3render/ms_hybrid.py","motion_context/nodes.py",
                "motion_context/layout_contract.py","mmh3_upscale/nodes.py"):
        if not (root/rel).is_file():
            raise RuntimeError("LD Hybrid dependency missing: "+str(root/rel))
    prefix=__package__+"._ld_native_vendor"
    for tail,path in (("",root),(".h3render",root/"h3render"),
                      (".motion_context",root/"motion_context"),(".mmh3_upscale",root/"mmh3_upscale")):
        name=prefix+tail
        if name not in sys.modules:
            mod=types.ModuleType(name)
            mod.__package__=name
            mod.__path__=[str(path)]
            mod.__spec__=importlib.machinery.ModuleSpec(name,loader=None,is_package=True)
            mod.__spec__.submodule_search_locations=mod.__path__
            sys.modules[name]=mod
    return (importlib.import_module(prefix+".h3render.ms_hybrid"),
            importlib.import_module(prefix+".motion_context.nodes"))

def installed_engine():
    import nodes
    master=nodes.NODE_CLASS_MAPPINGS.get("H3S2_H3MasterLD")
    if master is not None:
        hm=importlib.import_module(master.__module__)
        if not hm.__name__.endswith(".vendor.h3render.h3master"):
            raise RuntimeError("Hybrid probe requires the bundled LD engine")
        engine=importlib.import_module(hm.__package__+".ms_hybrid")
        motion=hm._mc()
    else:
        engine,motion=_isolated_vendor()
    ok,why=engine.context_windows_available()
    if not ok:
        raise RuntimeError("LD Hybrid unavailable: "+why)
    motion._ensure_layout_ok()
    return engine,motion.MiniMaxH3MotionContext().apply

class ZL_H3LDHybridProbe:
    CATEGORY="MiniMax H3/H3ZeroStudio Lab/experiments"
    FUNCTION="run"
    RETURN_TYPES=("LATENT","LATENT","STRING")
    RETURN_NAMES=("final_av","pass1_av","report")
    DESCRIPTION="Native LD single-latent Hybrid AV + optional Sound First, wired model/sigmas. Standalone pilot, not the Lab timeline."
    @classmethod
    def INPUT_TYPES(cls):
        return {"required":{
            "model":("MODEL",),"clip":("CLIP",),"vae":("VAE",),
            "sampler":("SAMPLER",),"sigmas":("SIGMAS",),
            "prompt":("STRING",{"multiline":True,"default":"","tooltip":"One prompt for all windows, or one per window separated by a line containing ==="}),
            "width":("INT",{"default":416,"min":64,"max":1536,"step":32}),
            "height":("INT",{"default":736,"min":64,"max":1536,"step":32}),
            "frames":("INT",{"default":56,"min":22,"max":192,"step":17}),
            "overlap":("INT",{"default":22,"min":5,"max":90,"step":17}),
            "segments":("INT",{"default":4,"min":2,"max":8}),
            "seed":("INT",{"default":424242,"min":0,"max":0x7fffffff}),
            "sound_first":("BOOLEAN",{"default":False}),
            "take_anchor":("BOOLEAN",{"default":True}),
            "pass2_mp":("FLOAT",{"default":1.03,"min":0.0,"max":1.3,"step":.01}),
            "refine_steps":("INT",{"default":3,"min":1,"max":12}),
            "refine_denoise":("FLOAT",{"default":.35,"min":.05,"max":1.0,"step":.05}),
            "refine_scheduler":(["beta57","simple","linear_quadratic","beta","sgm_uniform"],),
        },"optional":{"reference":("IMAGE",),"model_pass2":("MODEL",),"sampler_pass2":("SAMPLER",),
                       "upscaler_model":("STRING",{"default":"minimax_h3_latent_upscaler_3d_conv_v1_fp16.safetensors"})}}
    def run(self,model,clip,vae,sampler,sigmas,prompt,width,height,frames,overlap,segments,seed,
            sound_first,take_anchor,pass2_mp,refine_steps,refine_denoise,refine_scheduler,
            reference=None,model_pass2=None,sampler_pass2=None,
            upscaler_model="minimax_h3_latent_upscaler_3d_conv_v1_fp16.safetensors"):
        import torch
        from comfy_extras import nodes_minimax_h3 as mmh3
        from . import h3s_gen as gen
        lens,total=window_spec(frames,overlap,segments,width,height)
        engine,mc=installed_engine()
        if sigmas.ndim!=1 or len(sigmas)<3 or not torch.isfinite(sigmas).all() or float(sigmas[-1])!=0 or not bool((sigmas[:-1]>sigmas[1:]).all()):
            raise ValueError("Hybrid probe requires descending complete schedule ending at zero")
        ps=[x.strip() for x in prompt.split("\n===\n")]
        if len(ps)==1: ps*=segments
        if len(ps)!=segments or not all(ps):
            raise ValueError("Hybrid probe: one nonempty prompt, or exactly one per window")
        if pass2_mp and pass2_mp*1e6<=width*height:
            raise ValueError("Hybrid probe: pass2_mp must exceed first-pass canvas area")
        resolved=""
        if pass2_mp:
            import folder_paths
            resolved=engine._resolve_upscaler_model(upscaler_model)
            if Path(resolved).name.lower()!=Path(upscaler_model).name.lower() or not folder_paths.get_full_path("latent_upscale_models",resolved):
                raise ValueError("Hybrid probe: requested LD 3D upscaler is not installed; refusing fallback")
        # Use the same Lab Ref2VA encoder as the chain experiments.
        ims=[reference[:1]] if reference is not None else []
        t=time.perf_counter()
        with gen._reference_vae_scope():
            conds=[gen.encode_cond(clip,vae,p,ims,width,height,"match") for p in ps]
        if any(len(c)!=1 for c in conds):
            raise ValueError("Hybrid probe expects one conditioning entry per window")
        pl=engine.plan_windows(lens,overlap)
        if pl["frames"]!=total:
            raise RuntimeError("Hybrid probe: timeline mismatch")
        lat0,_=mmh3._empty_av_latent(width,height,total)
        prep=time.perf_counter()-t
        t=time.perf_counter()
        p1=engine.sample_hybrid_take(lat0,pl,conds,model=model,sampler=sampler,sigmas=sigmas,
            seed=seed,mc_apply=mc,sound_first=sound_first,use_take_anchor=take_anchor,
            keystone_attn=False,label="Lab LD Hybrid pilot")
        t1=time.perf_counter()-t
        t=time.perf_counter()
        final=p1
        if pass2_mp:
            final=engine.upscale_and_refine_take(p1,pl,conds,model=model_pass2 or model,
                sampler=sampler_pass2 or sampler,seed=seed,target_mp=pass2_mp,steps=refine_steps,
                denoise=refine_denoise,scheduler=refine_scheduler,upscaler_model=upscaler_model)
        t2=time.perf_counter()-t
        v,a=p1["samples"].unbind()
        fv,fa=final["samples"].unbind()
        if v.shape[2]!=pl["latents"] or fv.shape[2]!=pl["latents"] or a.shape[-1]!=pl["audio"]:
            raise RuntimeError("Hybrid probe: incorrect output timeline")
        if not torch.equal(a.cpu(),fa.cpu()):
            raise RuntimeError("Hybrid probe: second pass changed audio")
        if pass2_mp and tuple(fv.shape[-2:])==tuple(v.shape[-2:]):
            raise RuntimeError("Hybrid probe: requested second pass did not upscale")
        report=json.dumps({"engine":"LD ms_hybrid","plan":pl,"sound_first":sound_first,
            "take_anchor":take_anchor,"seed":seed,"sigmas":sigmas.tolist(),
            "engine_sha256":hashlib.sha256(Path(engine.__file__).read_bytes()).hexdigest(),"upscaler":resolved,
            "refine_steps":refine_steps,"refine_denoise":refine_denoise,"refine_scheduler":refine_scheduler,
            "pass1_shape":list(v.shape),"final_shape":list(fv.shape),
            "prep_s":prep,"pass1_s":t1,"pass2_s":t2,"audio_preserved":True},ensure_ascii=False)
        print("[H3ZS] "+report,flush=True)
        return final,p1,report
