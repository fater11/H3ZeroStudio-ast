"""Native motion-continuity experiments for H3ZeroStudio.
Inspired by H3 Motion Context (GPL-3.0), independent implementation for the
studio's own AV checkpoint and timeline contracts. No ComfyUI monkeypatches.
"""
import torch
from . import h3s_core as C

def extra_item(item,extra):
    if extra not in (0,17):raise ValueError("Motion tail must be a whole H3 cycle")
    n=int(item["frames"])+extra
    return dict(item,frames=n,end=int(item["start"])+n,latent_t=C.latent_t(n),audio_t=C.audio_len(n))

def trim_av(v,a,item):
    t,at=item["latent_t"],item["audio_t"]
    if v.shape[2]<t or a.shape[-1]<at:raise ValueError("Motion tail: sampler returned a short AV latent")
    return v[:,:,:t].contiguous(),a[...,:at].contiguous()

def validate_tail_budget(project,index,item,kind,images,video_refs):
    from . import h3s_budget as B
    import comfy.model_management as mm
    w,h=C.work_resolution(project["settings"],kind)
    seg=project["segments"][index]
    if item["frames"]>C.TRAINED_MAX_FRAMES:
        raise ValueError("Geiru tail exceeds the trained H3 duration; shorten the segment by 17 frames")
    cards=[project.get("cards",{}).get(row.get("id"),{}) for row in seg.get("cards",[]) if row.get("on",True)]
    tokens=B.segment_tokens(item,w,h,ref_images=len(images)+int(C.continuity_picture(project,index)),cards=cards)
    # Conservatively count all reference videos at target canvas size.
    for ref in video_refs or []:
        pixels=ref.get("frames") if isinstance(ref,dict) else ref
        n=len(pixels) if hasattr(pixels,"__len__") and not isinstance(pixels,(str,bytes)) else item["frames"]
        tokens+=B.canvas_tokens(w,h,C.latent_t(n))
    device=mm.get_torch_device()
    total=torch.cuda.get_device_properties(device).total_memory/2**30 if str(device).startswith("cuda") else B.available_vram_gb()
    limit=B.budget_tokens(total,headroom_gb=float(project["settings"].get("vram_headroom_gb",2) or 2))
    if not B.fits(tokens,limit):
        raise ValueError(f"Geiru tail exceeds estimated token budget ({tokens}/{limit}); shorten the segment or reduce resolution")

def soft_hold_weights(weights, denoise):
    """Fractional native mask: release a fixed fraction of existing lock weight."""
    denoise = float(denoise)
    if not 0 <= denoise <= 0.95:
        raise ValueError("pi hold denoise must be between 0 and 0.95")
    return weights if denoise == 0 else weights * (1.0 - denoise)


def exact_video_prefix(result,source,weights):
    if weights is None or source is None:return result
    keep=weights>=.999
    if not bool(keep.any()):return result
    result=result.clone()
    result[:,:,keep.to(result.device)]=source[:,:,keep.to(source.device)].to(result)
    return result

def context_prefix(previous,current,overlap,cycles=1):
    """Use history BEFORE the overlapping head; only whole 5-latent cycles."""
    if previous is None or overlap<=0 or previous.ndim!=5 or current.ndim!=5:return None
    if previous.shape[:2]!=current.shape[:2] or previous.shape[3:]!=current.shape[3:]:return None
    stop=previous.shape[2]-C.latent_t(overlap)
    n=min(int(cycles)*5,(stop//5)*5)
    return previous[:,:,stop-n:stop] if n>=5 else None

def decode_context(decode,current,previous=None,overlap=0,cycles=1):
    """Experimental causal VAE pre-roll; assert pixel count, never trim the delivered timeline."""
    prefix=context_prefix(previous,current,overlap,cycles)
    expected=C.frames_for_latent(current.shape[2])
    if prefix is None:
        out=decode(current)
    else:
        n=17*(prefix.shape[2]//5)
        out=decode(torch.cat((prefix.to(current),current),dim=2))
        if len(out)!=expected+n:raise ValueError("Motion VAE pre-roll: incompatible temporal layout")
        out=out[n:]
    if len(out)!=expected:raise ValueError("Motion VAE decode: unexpected frame count")
    return out

def sparse_hold(model,overlap,dense_after):
    if not overlap or not dense_after:return model
    if not 0<overlap<=56:
        raise ValueError("Sparse Hold supports overlap up to 56 pixel frames")
    import nodes
    cls=nodes.NODE_CLASS_MAPPINGS.get("MiniMaxH3SparseHold")
    if cls is None or not callable(getattr(cls,"apply",None)):
        raise RuntimeError("Sparse Hold requires the optional ComfyUI-H3-Motion-Context node pack")
    try:
        result=cls().apply(model,int(overlap),int(dense_after))
    except Exception as exc:
        raise ValueError("Sparse Hold requires supported native SOL-attn/SLA; VEDA/VSA compatibility is not established: "+str(exc)) from exc
    if not isinstance(result,(tuple,list)) or not result:raise RuntimeError("Sparse Hold returned no model")
    return result[0]


def tiled_refine(model,positive,video,audio,vmask,amask,sigmas,seed,tiles):
    import nodes
    import comfy.nested_tensor
    import comfy.patcher_extension as pe
    node=nodes.NODE_CLASS_MAPPINGS.get("DenoMiniMaxH3TiledSampler")
    if node is None or not callable(getattr(node,"sample",None)):
        raise RuntimeError("Chain Tiled Refine requires DENO MiniMax H3 Tiled Sampler")
    if model.get_callbacks(pe.CallbacksMP.ON_CLEANUP,"block_sparse_attention"):
        raise ValueError("Chain Tiled Refine does not support core BlockSparseAttention")
    if any(any(meta.get(k) is not None for k in ("area","mask","control")) for _,meta in positive):
        raise ValueError("Chain Tiled Refine does not support regional conditioning or ControlNet")
    if sigmas is None or float(sigmas[-1])!=0 or float(sigmas[0])<=0:
        raise ValueError("Chain Tiled Refine requires a complete positive-to-zero schedule")
    pack=comfy.nested_tensor.NestedTensor
    packet={"samples":pack((video,audio)),"noise_mask":pack((vmask,amask))}
    r=node.sample(model,positive,packet,sigmas,seed,*tiles)
    values=getattr(r,"result",None)
    if not values or not isinstance(values[0],dict) or "samples" not in values[0]:
        raise RuntimeError("DENO returned no chain AV latent")
    v,a=values[0]["samples"].unbind()
    if v.shape!=video.shape or a.shape!=audio.shape or a.dtype!=audio.dtype or not torch.equal(a.cpu(),audio.cpu()):
        raise RuntimeError("Chain Tiled Refine changed AV shape or protected draft audio")
    return values[0]["samples"]
