"""Native UltraFrame mode for the Lab timeline. Ref2VA only.

Stage 1 carries the clean low-resolution AV latent, never DWD pixels or stage 2
latents. Use the upstream legacy 17k+5 splice to match the Lab's timeline trim.
Keep the original adapter and runtime outside the Lab distribution.
"""
from pathlib import Path
import importlib
from . import h3s_ultraframe_pilot as P, h3s_experimental as E

UPSCALE="h3_upscaler_lms_v0.1.safetensors"
VERSION="ultraframe-native-v1"
MODES=("2+1","3+1")

def active(s):
    return s.get("final_mode")=="refine" and s.get("ultraframe_mode") in MODES

def validate(proj,model=None,custom=None):
    from . import h3s_core as C
    s=proj["settings"]
    if not active(s):return
    if not E.ready("UltraFrame"):raise RuntimeError("UltraFrame: install verified adapter and runtime")
    if model is not None or any(v is not None for v in (custom or {}).values()):
        raise ValueError("UltraFrame: use model presets; disconnect MODEL, SAMPLER and external Stage 2 inputs")
    if s.get("quality")=="draft":
        raise ValueError("UltraFrame: generate final clips, Stage 1 is an internal checkpoint")
    if proj.get("regions") or any(proj.get("run",{}).get(k) for k in ("region","face","audio")):
        raise ValueError("UltraFrame: Bridge / region / face and audio refinement not validated")
    if s.get("segmented_refine") or s.get("chain_tiled") or s.get("draft_from_final") or s.get("piflow_steps") or s.get("codecopsd_enabled"):
        raise ValueError("UltraFrame: incompatible extra sampling mode")
    if s.get("continuation_method")!="lf_protected" or s.get("continuity_ref"):
        raise ValueError("UltraFrame: use protected latent continuation without extra RGB reference")
    for i,seg in enumerate(proj["segments"]):
        pr=C.segment_preset(proj,i)
        if not pr or Path(str(pr.get("model","")).replace("\\","/")).name.lower() not in P.STOCK|P.CANDIDATES:
            raise ValueError(f"UltraFrame: select compatible pruned Ref2VA model for segment {i+1}")
        if pr.get("base")!="unet" or any(l.get("on") and (l.get("sm") or l.get("sc")) for l in pr.get("loras",[])):
            raise ValueError("UltraFrame: no extra LoRA stack or checkpoint loader")
        if not pr.get("clip"):raise ValueError("UltraFrame: select MiniMax H3 text encoder in the preset")
        if any(seg.get(k) for k in ("source","upscale","fr","ar","pin","freeze","cards","voice_bindings")) or C.kf_mode(proj,seg)!="t2v":
            raise ValueError("UltraFrame: plain Ref2VA segments only (no footage, cards, FLF or take overrides)")
        if C.video_refs(proj,seg) or C.audio_refs(proj,seg):raise ValueError("UltraFrame: image references only in this integration")
        if not 22<=int(seg["frames"])<=362:raise ValueError("UltraFrame: 22..362 frames per segment")
    for it in C.plan(proj):
        if it["link"]=="extend" and it["overlap"]!=22:
            raise ValueError("UltraFrame: exactly 22-frame Lab overlap required")
    if C.lock_clips(proj):raise ValueError("UltraFrame: locked soundtrack conditioning is not yet validated")
    if (proj.get("control") or {}).get("clips"):raise ValueError("UltraFrame: ControlNet not validated")
    w,h=C.resolution(s);dw,dh=C.work_resolution(s,"draft")
    if min(dw,dh)<256 or max(w,h)>2560:raise ValueError("UltraFrame: canvas outside supported pilot range")
    if len(C.plan(proj)) and any(not C.ordered_refs(proj,seg) for seg in proj["segments"]):
        raise ValueError("UltraFrame: each segment needs at least one image reference (Ref2VA only)")

def latent(v,a):
    from comfy.nested_tensor import NestedTensor
    return {"samples":NestedTensor((v,a))}

def parts(z):
    v,a=z["samples"].unbind()
    return v.detach().float().cpu(),a.detach().float().cpu()

def _sample(m,cond,z,sigmas,seed,callback=None):
    import comfy.sample,comfy.samplers,comfy.model_management as mm
    from comfy_extras.nodes_custom_sampler import BasicGuider,RandomNoise
    from comfy.nested_tensor import NestedTensor
    import comfy.utils
    g=BasicGuider.execute(m,cond)[0]
    noise=RandomNoise.execute(int(seed))[0]
    x=comfy.sample.fix_empty_latent_channels(m,z["samples"],z.get("downscale_ratio_spacial"),z.get("downscale_ratio_temporal"))
    z=dict(z,samples=x)
    last={}
    def cb(step,x0,current,total):
        mm.throw_exception_if_processing_interrupted()
        last["x0"]=x0
        if callback:callback(step,total)
    out=g.sample(noise.generate_noise(z),x,comfy.samplers.sampler_object("euler"),sigmas,
                 denoise_mask=z.get("noise_mask"),callback=cb,seed=int(seed))
    out=out.to(mm.intermediate_device())
    den=last.get("x0")
    if den is None:raise RuntimeError("UltraFrame: no denoised Stage 1 output")
    if out.is_nested and not den.is_nested:
        den=NestedTensor(comfy.utils.unpack_latents(den,[p.shape for p in out.unbind()]))
    den=m.model.process_latent_out(den.cpu())
    return {"samples":out},{"samples":den}

class Timeline:
    def __init__(self,proj,vae,avae,clip=None):
        self.proj=proj;self.vae=vae;self.avae=avae;self.clip=clip;self.models={};self.up=None
        if vae is None or avae is None:raise ValueError("UltraFrame: video and audio VAE required")
    def model(self,i):
        from . import h3s_core as C,h3s_models as M
        pr=C.segment_preset(self.proj,i)
        name=pr["model"];cn=pr["clip"]
        if name not in self.models:
            self.models.clear()
            self.models[name]=P.ZL_H3UltraFramePilotLoader().load(name)[0]
        return self.models[name],self.clip if self.clip is not None else M._load_clip(cn)[1]
    def conditioning(self,i,w,h,frames,refs,clip):
        from comfy_extras.nodes_minimax_h3 import MiniMaxH3ReferenceToVideo
        from . import h3s_core as C
        seg=self.proj["segments"][i];s=self.proj["settings"]
        prompt=C.compose_prompt(self.proj,i)
        result=MiniMaxH3ReferenceToVideo.execute(clip,prompt,w,h,frames,
            ref_image_size=s.get("ref_size","match"),vae=self.vae,audio_vae=self.avae,
            ref_images={f"ref_image_{n}":v for n,v in enumerate(refs)})
        return result[0],result[1]
    def draft(self,i,it,refs,prev,callback):
        from . import h3s_core as C
        s=self.proj["settings"];m,c=self.model(i);w,h=C.work_resolution(s,"draft")
        cond,z=self.conditioning(i,w,h,it["frames"],refs,c)
        if it["link"]=="extend":
            if prev is None:raise RuntimeError("UltraFrame: missing clean previous Stage 1 latent")
            package="_h3lab_ultraframe_"+E.ULTRA_REV[:8]
            ext=importlib.import_module(package+".extend_nodes")
            z,trim,ov=ext.splice_stage1_continuation(z,latent(prev["v"],prev["a"]),overlap_frames=22,continue_audio=True)
            if (trim,ov)!=(0,22):raise RuntimeError("UltraFrame: unexpected timeline seam layout")
        a,_=P.schedules(m,s["ultraframe_mode"])
        _,den=_sample(m,cond,z,a,C.effective_params(self.proj,i)["seed"],callback)
        return parts(den)
    def final(self,i,it,refs,draft,callback):
        from . import h3s_core as C
        from comfy_extras.nodes_minimax_h3 import MiniMaxH3LatentUpscaleWithModel
        from comfy_extras.nodes_hunyuan import LatentUpscaleModelLoader
        s=self.proj["settings"];m,c=self.model(i);w,h=C.resolution(s)
        cond,_=self.conditioning(i,w,h,it["frames"],refs,c)
        if self.up is None:self.up=LatentUpscaleModelLoader.execute(UPSCALE)[0]
        z=MiniMaxH3LatentUpscaleWithModel.execute(self.up,latent(draft["v"],draft["a"]),w,h)[0]
        _,sig=P.schedules(m,s["ultraframe_mode"])
        out,_=_sample(m,cond,z,sig,C.effective_params(self.proj,i)["seed"]+1,callback)
        pixels=P._runtime().get_dwd_pixels(out).cpu()
        if pixels.shape!=(it["frames"],h,w,3):raise RuntimeError("UltraFrame: DWD output shape mismatch")
        v,a=parts(out)
        return v,a,pixels
