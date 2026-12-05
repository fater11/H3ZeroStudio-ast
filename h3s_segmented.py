"""Experimental temporal refinement of a cached draft; preserve original AV timeline."""
import torch
from . import h3s_core as core

def windows(T, A, sec, overlap):
    if T < 2 or (T-2)%5:
        raise ValueError("Segmented HiRes: invalid H3 temporal grid")
    k=(T-2)//5
    m=min(k,{2:3,3:4,5:7}[int(sec)])
    o=0 if int(overlap)==5 else 1
    starts=[0]
    while starts[-1]+m<k:
        starts.append(starts[-1]+max(1,m-o))
    out=[]
    for st in starts:
        end=min(k,st+m)*5+2
        a0=round(st*17*core.AUDIO_LATENT_FPS/core.FPS)
        a1=A if end==T else min(A,a0+core.audio_len(core.frames_for_latent(end-st*5)))
        if not 0<=a0<a1<=A:raise ValueError("Segmented HiRes: invalid audio window")
        out.append((st*5,end,a0,a1))
    return out

def tone_anchor(result, source, strength):
    """Bounded per-frame, per-channel spatial statistics, referenced to THIS draft window."""
    if strength<=0:return result
    y=result.float(); x=source.float()
    ym=y.mean((-2,-1),keepdim=True); xm=x.mean((-2,-1),keepdim=True)
    ys=y.std((-2,-1),unbiased=False,keepdim=True)
    xs=x.std((-2,-1),unbiased=False,keepdim=True)
    gain=(xs/ys.clamp_min(1e-5)).clamp(.85,1.15)
    shift=(xm-ym).clamp(-.25,.25)
    return y+float(strength)*((y-ym)*(gain-1)+shift)

def refine_windows(v,a,plan, lift, sample, previous=None, prefix=0, strength=.25):
    """CPU-owned output; each sample sees only its local source + exact accepted prefix."""
    T=v.shape[2];out=None;cursor=0
    if prefix and (previous is None or previous.shape[2]<prefix):
        raise ValueError("Segmented HiRes: previous final overlap missing")
    for v0,v1,a0,a1 in plan:
        source=lift(v[:,:,v0:v1]).float().cpu()
        if out is None:
            out=torch.empty((*source.shape[:2],T,*source.shape[3:]),dtype=source.dtype)
        if source.shape[2]!=v1-v0:raise ValueError("Segmented HiRes: upscaler temporal shape mismatch")
        if v0>cursor:raise ValueError("Segmented HiRes: gap in window plan")
        x=source.clone()
        lock=max(0,min(v1,max(cursor,prefix))-v0)
        if lock:
            committed=min(lock,max(0,cursor-v0))
            if committed:x[:,:,:committed]=out[:,:,v0:v0+committed]
            if lock>committed:
                x[:,:,committed:lock]=previous[:,:,previous.shape[2]-prefix+v0+committed:previous.shape[2]-prefix+v0+lock].to(x)
        pinned=x[:,:,:lock].clone() if lock else None
        ac=a[...,a0:a1].clone()
        y=sample(x,ac,lock,v0,a0).float().cpu()
        if y.shape!=source.shape or not torch.isfinite(y).all():raise ValueError("Segmented HiRes: invalid sampled video")
        y=tone_anchor(y,source,strength)
        if lock:y[:,:,:lock]=pinned
        out[:,:,max(cursor,v0):v1]=y[:,:,max(cursor-v0,0):]
        cursor=max(cursor,v1)
    if out is None or cursor!=T:raise ValueError("Segmented HiRes: incomplete output")
    return out,a.float().cpu()

def validate(project,index,items):
    s=project["settings"];seg=project["segments"][index];it=items[index]
    if s.get("piflow_steps") or s.get("chain_tiled") or s.get("draft_from_final") or s.get("ld_refine_independent") or s.get("ld_context","off")!="off":
        raise ValueError("Segmented HiRes: use ordinary Ref2VA, draft-to-draft context, no pi/LD/Chain Tiled")
    if seg.get("source") or core.kf_mode(project,seg)!="t2v" or core.control_window(project,it):
        raise ValueError("Segmented HiRes pilot: Ref2VA only, no footage, FLF or ControlNet")
    if s.get("upscale_method")!="learned":raise ValueError("Segmented HiRes requires a learned latent upscaler")
    if it["overlap"]==5 and not (seg.get("overlap_blocks")==core.LF_NATIVE_FIVE and s.get("continuation_method") in ("lf_protected","lf_guide")):raise ValueError("Segmented HiRes: legacy pi Five Frame Anchor is unsupported between authored clips")
    if it["link"]=="extend" and it["overlap"] and not s.get("lock_overlap"):
        raise ValueError("Segmented HiRes: enable Lock Overlap for draft continuation")
    w,h=core.resolution(s)
    if float(s["segmented_draft_mp"])*1e6>w*h+1e-6:
        raise ValueError("Segmented HiRes: draft megapixels exceed final canvas")

def run(model,clip,vae,project,index,items,draft,prev,refs,ref_audios,previous_draft,step_cb=None,preview_cb=None):
    import comfy.model_management as mm
    import comfy.nested_tensor
    from . import h3s_gen as gen, h3s_upscale as up
    validate(project,index,items)
    s=project["settings"];seg=project["segments"][index];it=items[index]
    w,h=core.resolution(s);v,a=draft["v"],draft["a"]
    if v.shape[2]!=it["latent_t"] or a.shape[-1]!=it["audio_t"]:
        raise ValueError("Segmented HiRes: source AV does not match timeline")
    if w<v.shape[-1]*16 or h<v.shape[-2]*16:
        raise ValueError("Segmented HiRes: final canvas smaller than draft")
    plan=windows(v.shape[2],a.shape[-1],s["segmented_window_sec"],s["segmented_overlap_frames"])
    prefix=core.latent_t(it["overlap"]) if index and it["link"]=="extend" and it["overlap"] else 0
    previous=prev.get("v") if prefix and prev else None
    if prefix and (previous is None or previous.shape[-2:]!=(h//16,w//16)):
        raise ValueError("Segmented HiRes: matching predecessor final is required")
    images=list(refs)
    if core.continuity_picture(project,index):
        if not previous_draft or previous_draft.get("last_frame") is None:raise ValueError("Segmented HiRes: previous draft reference missing")
        images.append(previous_draft["last_frame"])
    cards=gen.holder_cards(project,seg,vae,"refine_identity" if s.get("refine_identity_images") else "refine")
    identity_ids={cid for _item,_block,cid in (cards or {}).get("image",()) if (project.get("cards",{}).get(cid) or {}).get("vkind")!="image"} if s.get("refine_identity_images") else set()
    prompt=(s.get("refine_prompt") or "").strip() or core.compose_prompt(project,index,video=False,identity_image_ids=identity_ids)
    prompt+="\nRefine the existing video only. Preserve its ongoing motion, exact composition, scene, lighting and timing. Do not restart the action."
    p=core.pass_params(project,index,"refine")
    pos=gen.encode_cond(clip,vae,prompt,images,w,h,s.get("ref_size","match"),ref_audios,cards=cards)
    neg=pos if p["cfg"]==1 else gen.encode_cond(clip,vae,s.get("negative") or "",images,w,h,s.get("ref_size","match"),ref_audios,cards=cards)
    m=gen.apply_shift(model,p["shift_video"],p["shift_audio"]) if p["shift_video"]>0 else model.clone()
    gen.check_custom_sigmas(p)
    sigmas=gen.CUSTOM["sigmas_pass2"]
    if sigmas is None:sigmas=gen.pass_sigmas(m,p,True)
    p["steps"]=len(sigmas)-1
    seed=core.noise_seed_for(project,index,"refine")
    dev=mm.intermediate_device()
    gen.log(f"  Segmented HiRes: {len(plan)} windows; source {v.shape[-1]*16}x{v.shape[-2]*16} -> {w}x{h}; sigmas {sigmas.tolist()}; original audio retained")
    if hasattr(preview_cb,"set_sigmas"):preview_cb.set_sigmas([float(x) for x in sigmas.tolist()])
    def lift(x):
        mm.throw_exception_if_processing_interrupted()
        z=up.learned_upscale(x,w,h,s.get("upscale_model") or None)
        if z is None:raise RuntimeError("Segmented HiRes: trained upscaler unavailable")
        return z
    def sample(x,ac,lock,v0,a0):
        mm.throw_exception_if_processing_interrupted()
        mask=torch.ones_like(x[:,:1]);mask[:,:,:lock]=0
        amask=torch.zeros([1,1,2,ac.shape[-1]],dtype=ac.dtype)
        pack=comfy.nested_tensor.NestedTensor
        samples=pack((x.to(dev),ac.to(dev)))
        noise=gen.position_noise(x,ac,seed,it["start"]+17*(v0//5))
        def cb(step,x0,y,total):
            mm.throw_exception_if_processing_interrupted()
            if preview_cb is not None:
                try:preview_cb(step,x0,y,total)
                except Exception:pass
            if step_cb is not None:step_cb(step,total)
        gen.log(f"  Segmented HiRes window {v0}:{v0+x.shape[2]} latent rows; hold {lock}")
        result=gen.sample_pass(m,noise,p["steps"],p["cfg"],p["sampler"],p["scheduler"],pos,neg,samples,1.,cb,p["seed"],noise_mask=pack((mask,amask)),sigmas=sigmas,second=True,advanced=True,prefer_stage_sampler=True)
        vv,aa=result.unbind()
        if aa.shape!=ac.shape:raise ValueError("Segmented HiRes: sampled audio shape differs")
        return vv
    return refine_windows(v,a,plan,lift,sample,previous,prefix,s["segmented_tone_strength"])

def decode(vae,v,settings,previous=None,overlap=0):
    """Separate VAE tiling overlap, expressed in pixel frames (not sampler overlap)."""
    import comfy.model_management as mm
    from . import h3s_gen as gen,h3s_motion as motion,h3s_upscale as up
    def one(z):
        x=z.to(mm.intermediate_device())
        if not settings.get("segmented_vae_tiled"):
            try:return gen.decode_video(vae,x)
            except Exception as exc:
                if not up.is_oom(exc):raise
                up.free_vram()
        tcomp=vae.temporal_compression_decode()
        sc=vae.spacial_compression_decode()
        if not tcomp or not sc:raise ValueError("Segmented HiRes: unsupported VAE compression")
        tt=max(2,64//int(tcomp));ot=max(1,min(tt//2,int(settings["segmented_vae_overlap"])//int(tcomp)))
        img=vae.decode_tiled(x,tile_x=max(1,512//int(sc)),tile_y=max(1,512//int(sc)),overlap=max(1,64//int(sc)),tile_t=tt,overlap_t=ot)
        return img.reshape((-1,)+tuple(img.shape[-3:]))[...,:3].float().cpu()
    # Decode the same aligned windows with a causal lead-in; keep already accepted pixels.
    # This still uses one CPU frame tensor per authored segment, not a whole-film RGB buffer.
    T=v.shape[2];expected=core.frames_for_latent(T)
    plan=windows(T,core.audio_len(expected),settings["segmented_window_sec"],settings["segmented_overlap_frames"])
    out=None;cursor=0
    for v0,v1,_,_ in plan:
        mm.throw_exception_if_processing_interrupted()
        z=v[:,:,v0:v1]
        if v0==0:
            fr=motion.decode_context(one,z,previous,overlap,1)
        else:
            lead=min(5,v0)
            fr=one(torch.cat((v[:,:,v0-lead:v0],z),dim=2))
            fr=fr[17*(lead//5):]
        n=core.frames_for_latent(v1-v0);p0=17*(v0//5)
        if len(fr)!=n or p0>cursor or p0+n>expected:raise ValueError("Segmented HiRes: invalid VAE window length")
        if out is None:out=torch.empty((expected,*fr.shape[1:]),dtype=fr.dtype)
        skip=cursor-p0
        out[cursor:p0+n]=fr[skip:]
        cursor=p0+n
        del fr
    if cursor!=expected:raise ValueError("Segmented HiRes: incomplete VAE timeline")
    return out
