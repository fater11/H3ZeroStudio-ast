"""Opt-in Geiru integration. Original overlap restoration remains owned by Lab.
External GPL nodes are used through their published interface.
"""
import torch

def active(s):
    return bool(s.get("geiru_anchor") or s.get("geiru_noise",0)>0 or s.get("geiru_hybrid"))

def validate_settings(s):
    if not active(s):return
    if s.get("final_mode")!="full" or s.get("quality")!="final" or s.get("segmented_refine"):
        raise ValueError("Geiru experiment: single-pass final only")
    if s.get("piflow_steps") and not s.get("pi_nondwd"):
        raise ValueError("Geiru experiment: DWD not supported; use Non-DWD or Turbo")
    if s.get("accel",{}).get("veda") or s.get("accel",{}).get("sparse"):
        raise ValueError("Geiru experiment: disable VEDA / sparse until tested")
    if s.get("geiru_hybrid"):
        if s.get("piflow_steps"):
            raise ValueError("Geiru Hybrid Windows: first test with ordinary Turbo only")
        if not 0<int(s["geiru_switch_step"])<int(s["steps"]):
            raise ValueError("Geiru Hybrid Windows: switch step must be below total steps")
        if not 5<=int(s["geiru_window_overlap"])<int(s["geiru_window"]):
            raise ValueError("Geiru Hybrid Windows: overlap must be shorter than window")
        if (int(s["geiru_window"])-5)%17 or (int(s["geiru_window_overlap"])-5)%17:
            raise ValueError("Geiru Hybrid Windows: use 17n+5 frames")
    elif s.get("continuation_method") not in ("lf_protected","lf_pi_protected"):
        raise ValueError("Geiru scene anchor/noise pilot currently requires Protected")
    if s.get("geiru_anchor") and not 0<=int(s["geiru_late_step"])<int(s["steps"]):
        raise ValueError("Geiru Late Lock: step must be below total steps")

def nodes_required(s):
    import nodes
    names=[]
    if s.get("geiru_hybrid"):names.append("H3ClownHybridWindows")
    if s.get("geiru_anchor") and not s.get("geiru_hybrid"):
        if s.get("geiru_balance",1)!=1:names.append("GeiruKeystoneAttention")
        if s.get("geiru_late_step"):names.append("H3ClownLateLock")
    for name in names:
        if name not in nodes.NODE_CLASS_MAPPINGS:
            raise RuntimeError(f"Geiru experiment: {name} not loaded; install/update external Geiru and restart")
    if s.get("geiru_anchor") and s.get("geiru_balance",1)!=1:
        import sys
        # Require our no-SDPA external backend on the loaded package, not merely on disk.
        cls=nodes.NODE_CLASS_MAPPINGS.get("GeiruKeystoneAttention")
        mod=sys.modules.get(cls.__module__) if cls is not None else None
        if s.get("geiru_hybrid"):
            hcls=nodes.NODE_CLASS_MAPPINGS.get("H3ClownHybridWindows")
            hmod=sys.modules.get(hcls.__module__) if hcls is not None else None
            hpkg=hmod.__package__ if hmod is not None else ""
            hybrid=sys.modules.get(hpkg+".hybrid_keystone_attention")
            if hybrid is None or not callable(getattr(hybrid,"_h3zs_attention",None)):
                raise RuntimeError("Geiru Hybrid Windows: no-SDPA backend not loaded; restart ComfyUI")
        if mod is None or not callable(getattr(mod,"_h3zs_attention",None)):
            raise RuntimeError("Geiru experiment: no-SDPA external backend is not loaded; restart ComfyUI")
    return nodes.NODE_CLASS_MAPPINGS

def anchor_frame(v):
    if not isinstance(v,torch.Tensor) or v.ndim!=5 or v.shape[2]<1:
        raise ValueError("Geiru: invalid scene opener AV latent")
    return v[:,:,:1].detach().float().cpu().contiguous().clone()

def prepare(s,video,w_v,guard,anchor):
    """Sample with altered hidden overlap; preserve native original guard."""
    v=video.clone();w=w_v.clone()
    n=guard[0].shape[2]
    if n<2 or n>=v.shape[2] or not bool((w[:n]==1).all()):
        raise ValueError("Geiru: expected original protected prefix >=2 latent rows")
    amount=float(s.get("geiru_noise",0))
    if amount>0:
        ramp=torch.linspace(amount,0.,n,device=w.device,dtype=w.dtype)
        if s.get("geiru_anchor"):ramp[0]=0
        w[:n]=1-ramp
    if s.get("geiru_anchor"):
        if anchor is None or tuple(anchor.shape)!=tuple(v[:,:,:1].shape):
            raise ValueError("Geiru: missing or mismatched scene opener anchor")
        v[:,:,:1]=anchor.to(v)
        w[0]=1
    return v,w,n

def patch_model(m,s,samples,mask,n,log):
    """Use external nodes on the actual native nested AV mask."""
    if not s.get("geiru_anchor"):return m
    classes=nodes_required(s)
    data={"samples":samples,"noise_mask":mask,"geiru_protection":True,
          "clown_keyframe_slots":[0],"geiru_held_latents":list(range(n))}
    if s.get("geiru_late_step"):
        m,_=classes["H3ClownLateLock"]().patch(m,data,int(s["geiru_late_step"]),"keystone slot (front)")
    b=float(s.get("geiru_balance",1))
    if b!=1:
        m=classes["GeiruKeystoneAttention"]().patch(m,data,b,"lighting blocks",
                  "31-33, 36-44, 47",True,take_from="context slice",head_chunks=14)[0]
    log(f"  Geiru scene anchor: balance {b}, late step {s['geiru_late_step']}, noise {s['geiru_noise']}; exact native restoration")
    return m

def patch_hybrid(m,s,frames,steps,log):
    if frames<=int(s["geiru_window"]):
        raise ValueError("Geiru Hybrid Windows: segment must exceed window length")
    if int(s["geiru_switch_step"])>=steps:
        raise ValueError("Geiru Hybrid Windows: effective steps must exceed switch step")
    classes=nodes_required(s)
    m=classes["H3ClownHybridWindows"]().patch(m,context_length=int(s["geiru_window"]),
          context_overlap=int(s["geiru_window_overlap"]),switch_step=int(s["geiru_switch_step"]),
          keystone_swap=bool(s["geiru_anchor"]),keystone_step=int(s["geiru_late_step"]),
          keystone_attention=bool(s["geiru_anchor"] and s["geiru_balance"]!=1),
          balance=float(s["geiru_balance"]),context_noise=s["geiru_noise"]>0,
          context_noise_strength=float(s["geiru_noise"]),context_noise_fade="linear",
          head_chunks=14,crash_protection=False)[0]
    log("  Geiru Hybrid Windows: isolated single-segment experiment; crash protection off")
    return m
