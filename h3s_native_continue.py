"""Native AV continuation for the Lab sampler. Attribution and license: dev/licenses/native-continuation-MIT.txt."""
import inspect
import torch

def validate(s,kind,init,guide,control,kf):
    if (s.get("piflow_steps") or s.get("final_mode")=="luna" or s.get("legacy_continuation")
        or s.get("ld_context","off")!="off" or s.get("latent_norm","off")!="off"
        or s.get("motion_masked_hold") or s.get("motion_drop") or s.get("motion_sparse_after")
        or s.get("video_ramp_frames") or s.get("anchor") or s.get("chain_tiled") or s.get("draft_from_final")
        or not s.get("lock_overlap") or s.get("context_carry")!="latent"
        or init is not None or guide is not None or control or kf!="t2v"):
        raise ValueError("Native continuation: ordinary Ref2VA, native latent overlap only; disable other context methods, FLF and footage")

def require_native(guide):
    from comfy.ldm.minimax import model
    if guide and "keyframes" not in inspect.signature(model.PackedLayout).parameters:
        raise RuntimeError("Native GUIDE requires native H3 keyframe guides")
    # Fail closed rather than monkey-patch a live ComfyUI process.
    classes=[c for c in vars(model).values() if inspect.isclass(c) and getattr(c,"__module__",None)==model.__name__ and hasattr(c,"_forward")]
    for cls in classes:
        try:
            src="".join(inspect.getsource(cls._forward).split())
            outer="".join(inspect.getsource(cls.forward).split())
        except (OSError,TypeError,AttributeError):continue
        if ("mask_row_values(denoise_mask" in src and "audio_denoise_mask" in src
            and "rows_t=(1.0-m*sigma_v" in src and "rows_t=(1.0-m*sigma_a" in src):
            return
        if ("out[0]=out[0]*denoise_mask" in outer or "out[0]*=denoise_mask" in outer) and ("out[1]=out[1]*audio_denoise_mask" in outer or "out[1]*=audio_denoise_mask" in outer):
            return
    raise RuntimeError("Native mask contract not recognized in this ComfyUI build")

def prepare(video,audio,lock_v,lock_a,w_v,w_a,guide,audio_steps):
    if lock_v is None or w_v is None:raise ValueError("Native continuation needs a protected video prefix")
    n=int((w_v>=1).sum())
    if not 0<n<video.shape[2] or not bool((w_v[:n]==1).all()) or bool((w_v[n:]!=0).any()):
        raise ValueError("Expected contiguous hard video prefix")
    vp=lock_v[:,:,:n].clone()
    ap=None;sel=None
    if lock_a is not None and w_a is not None:
        sel=w_a>=1
        if sel.any():ap=lock_a[...,sel].clone()
    guard=(vp,ap,sel)
    keys=[]
    if guide:
        g={"resolved_frame_index":0,"latent":vp.float().cpu().clone()}
        video=video.clone();video[:,:,:n]=0
        w_v=w_v.clone();w_v[:n]=0
        if audio_steps and ap is not None and bool(sel[:audio_steps].all()):
            g["audio_latent"]=lock_a[...,:audio_steps].float().cpu().clone()
            audio=audio.clone();audio[...,:audio_steps]=0
            w_a=w_a.clone();w_a[:audio_steps]=0
        keys.append(g)
    return guard,video,audio,w_v,w_a,keys

def restore(guard,v,a):
    vp,ap,sel=guard;n=vp.shape[2]
    vp=vp.to(v);drift=float((v[:,:,:n].float()-vp.float()).abs().max())
    v=v.clone();v[:,:,:n]=vp
    if not torch.equal(v[:,:,:n],vp):raise RuntimeError("Native video prefix restore failed")
    if ap is not None:
        sel=sel.to(a.device);ap=ap.to(a)
        a=a.clone();a[...,sel]=ap
        if not torch.equal(a[...,sel],ap):raise RuntimeError("Native audio prefix restore failed")
    return v,a,f"Native prefix guard: {n} video rows restored exactly; pre-restore delta {drift:.3e}"
