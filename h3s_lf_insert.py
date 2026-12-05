"""Experimental native two-ended native latent insertion.
Source algorithm: Native before.py/bridge.py (MIT, dev/licenses/native-continuation-MIT.txt).
Standalone window generation: never edits the input takes or the Lab timeline.
"""
import json
import torch
from . import h3s_core as C

def plan_insert(seconds, head, tail):
    """Choose a H3 window with enough new rows and preserve suffix audio phase.
    Bridge retains its right overlap; the original right take skips that same head.
    Before drops its right overlap; the original first take stays intact.
    """
    head,tail=int(head),int(tail)
    if head not in (0,5,22,39,56) or tail not in (5,22,39,56):
        raise ValueError("Invalid native insertion overlap")
    requested=max(1,round(float(seconds)*C.FPS))
    trim=head if head else tail
    target=C.snap_frames(requested+trim)
    choices=[]
    for f in range(max(C.MIN_FRAMES,target-51),min(C.MAX_FRAMES,target+51)+1,17):
        if (f-5)%17 or f-trim<=0 or (f-trim)%3:continue
        if C.latent_t(f)-(C.latent_t(head) if head else 0)-C.latent_t(tail)<5:continue
        if C.audio_len(f)-C.audio_len(f-tail)!=C.audio_len(tail):continue
        choices.append(f)
    if not choices:raise ValueError("No compatible insertion window; change duration or overlaps")
    f=min(choices,key=lambda x:(abs(x-trim-requested),-x))
    return dict(mode="bridge" if head else "before",frames=f,head=head,tail=tail,
                added_frames=f-trim,requested_frames=requested,trim_start=head,trim_end=0 if head else tail,
                right_trim=tail if head else 0,latent_t=C.latent_t(f),audio_t=C.audio_len(f))

def streams(latent):
    s=latent["samples"]
    if not getattr(s,"is_nested",False):raise ValueError("Expected nested H3 AV LATENT")
    v,a=s.unbind()
    if v.ndim!=5 or a.ndim!=4 or v.shape[:2]!=(1,24) or a.shape[:3]!=(1,32,2):
        raise ValueError("Expected native H3 video/audio shapes")
    return v,a

def prepare(plan,right,left=None,keep_audio=True):
    rv,ra=streams(right); lv,la=streams(left) if left is not None else (None,None)
    head,tail=plan["head"],plan["tail"]
    if bool(head)!=(lv is not None):raise ValueError("Bridge requires a left anchor; Before does not")
    t,at=plan["latent_t"],plan["audio_t"]
    v=torch.zeros((1,24,t,*rv.shape[-2:]),dtype=rv.dtype,device="cpu")
    a=torch.zeros((1,32,2,at),dtype=ra.dtype,device="cpu")
    vm=torch.ones_like(v[:,:1]);am=torch.ones_like(a[:,:1])
    nt=C.latent_t(tail);na=C.audio_len(tail)
    if rv.shape[2]<nt or ra.shape[-1]<na:raise ValueError("Right take too short")
    v[:,:,-nt:]=rv[:,:,:nt].cpu();vm[:,:,-nt:]=0
    if keep_audio:a[...,-na:]=ra[...,:na].cpu();am[...,-na:]=0
    if head:
        nh=C.latent_t(head);ah=C.audio_len(head)
        if lv.shape[-2:]!=rv.shape[-2:] or lv.shape[2]<nh or la.shape[-1]<ah:raise ValueError("Left take mismatch or too short")
        if keep_audio and la.shape[-1]-C.audio_len(C.frames_for_latent(lv.shape[2])-head)!=ah:
            raise ValueError("Left audio phase mismatch; choose another overlap")
        v[:,:,:nh]=lv[:,:,-nh:].cpu();vm[:,:,:nh]=0
        if keep_audio:a[...,:ah]=la[...,-ah:].cpu();am[...,:ah]=0
    return v,a,vm,am

def restore(v,a,source):
    sv,sa,vm,am=source
    if v.shape!=sv.shape or a.shape!=sa.shape:raise ValueError("Sampled AV shape mismatch")
    v=v.cpu().clone();a=a.cpu().clone()
    v=torch.where(vm==0,sv.to(v),v);a=torch.where(am==0,sa.to(a),a)
    if not torch.equal(v.masked_select((vm==0).expand_as(v)),sv.to(v).masked_select((vm==0).expand_as(v))):
        raise RuntimeError("Protected video edge changed")
    if not torch.equal(a.masked_select((am==0).expand_as(a)),sa.to(a).masked_select((am==0).expand_as(a))):
        raise RuntimeError("Protected audio edge changed")
    return v,a

class ZL_H3NativeInsert:
    @classmethod
    def INPUT_TYPES(cls):
        return {"required":{"model":("MODEL",),"positive":("CONDITIONING",),"negative":("CONDITIONING",),
            "right":("LATENT",),"seconds":("FLOAT",{"default":5.0,"min":1.0,"max":20.0,"step":.1}),
            "right_overlap":([5,22,39,56],{"default":22}),"left_overlap":([5,22,39,56],{"default":22}),
            "keep_audio":("BOOLEAN",{"default":True}),"seed":("INT",{"default":0,"min":0,"max":2**63-1}),
            "steps":("INT",{"default":4,"min":1,"max":100}),"cfg":("FLOAT",{"default":1.0,"min":1.0,"max":20.0})},
            "optional":{"left":("LATENT",)}}
    RETURN_TYPES=("LATENT","STRING")
    RETURN_NAMES=("window_with_hidden_edges","trim_plan")
    FUNCTION="run"
    CATEGORY="MiniMax H3/H3ZeroStudio Lab/Experimental"
    DESCRIPTION="Before without left input; Bridge with left input. Native pinned AV edges. Returns a new independent window and trim metadata; does not modify existing takes."
    def run(self,model,positive,negative,right,seconds,right_overlap,left_overlap,keep_audio,seed,steps,cfg,left=None):
        import comfy.sample
        import comfy.nested_tensor
        import comfy.model_management
        from . import h3s_native_continue as LF,h3s_gen as G
        LF.require_native(False)
        plan=plan_insert(seconds,int(left_overlap) if left is not None else 0,int(right_overlap))
        src=prepare(plan,right,left,keep_audio)
        v,a,vm,am=src
        def clean(cond):
            out=[]
            for e,md in cond:
                md=dict(md)
                # The native protected edges are the authoritative guides.
                if md.get("minimax_keyframes"):raise ValueError("Insertion requires REF2VA conditioning without frame guides")
                out.append([e,md])
            return out
        pos=clean(positive);neg=pos if cfg==1 else clean(negative)
        model=G.apply_shift(model,12.,3.)
        dev=comfy.model_management.intermediate_device()
        pack=comfy.nested_tensor.NestedTensor
        samples=pack((v.to(dev),a.to(dev)))
        noise=comfy.sample.prepare_noise(samples,int(seed))
        mask=pack((vm,am))
        def cb(*_):comfy.model_management.throw_exception_if_processing_interrupted()
        out=comfy.sample.sample(model,noise,int(steps),float(cfg),"euler","simple",pos,neg,samples,denoise=1.,noise_mask=mask,seed=int(seed),callback=cb)
        v,a=restore(*out.unbind(),src)
        print("[H3 Native Insert] "+json.dumps(plan),flush=True)
        return {"samples":pack((v,a))},json.dumps(plan)
