"""Native AUTO risk classifier, adapted from continuity.py (MIT).
Resolve BEFORE submitting an extension; the resulting project is an ordinary
Lab project with explicit frame count and overlap and deterministic cache keys.
"""
import copy,math
import torch
from . import h3s_core as C

POOLS={"balanced":(5,22,39),"safe":(22,39,56)}
VERSION="lf_auto_v1"

def activity(value,axis):
    m=value.detach().movedim(axis,0)
    m=m.reshape(m.shape[0],-1)
    m=m[:,::max(1,math.ceil(m.shape[1]/2048))].float().cpu()
    if m.shape[0]<3:return dict(steps=len(m),baseline=0.,tail=0.,tail_ratio=1.,spike_ratio=1.)
    d=(m[1:]-m[:-1]).abs().mean(1)/m[:-1].abs().mean(1).clamp_min(1e-6)
    d=d[torch.isfinite(d)]
    if not len(d):raise ValueError("Invalid source latent")
    baseline=float(d.median());tail=d[-min(len(d),max(2,math.ceil(len(d)*.25))):]
    return dict(steps=len(m),baseline=baseline,tail=float(tail.median()),
                tail_ratio=float(tail.median())/max(baseline,1e-6),
                spike_ratio=float(tail.max())/max(baseline,1e-6))

def choose(v,a,profile,visible_frames,preserve_audio=True):
    if profile not in POOLS:raise ValueError("Unknown AUTO profile")
    if v.ndim!=5 or (v.shape[2]-2)%5:raise ValueError("Invalid video latent grid")
    available=C.frames_for_latent(v.shape[2])
    pool=[n for n in POOLS[profile] if n<available and C.snap_frames(visible_frames+n)==visible_frames+n]
    if not pool:raise ValueError("No compatible native overlap")
    video=activity(v,2);audio=activity(a,-1) if preserve_audio and a is not None else None
    stats=[video]+([audio] if audio is not None else [])
    ratio=max(x["tail_ratio"] for x in stats);spike=max(x["spike_ratio"] for x in stats)
    if any(x["steps"]<5 for x in stats):risk="MEDIUM"
    elif ratio>=1.35 or spike>=2.20:risk="HIGH"
    elif ratio<=.82 and spike<=1.45:risk="LOW"
    else:risk="MEDIUM"
    selected=pool[{"LOW":0,"MEDIUM":len(pool)//2,"HIGH":len(pool)-1}[risk]]
    return dict(version=VERSION,profile=profile,selected_frames=selected,candidates=pool,
                risk=risk,score=max(ratio,.65*spike),video=video,audio=audio,
                reason=f"{risk} tail-change risk; overlap {selected}F")

def resolve_next(project,index,previous,profile,visible_frames=119):
    """Pure update, never mutates the original project or prior accepted takes."""
    if index<1 or index>=len(project["segments"]):raise ValueError("Select an extension")
    p=copy.deepcopy(project);s=p["settings"];seg=p["segments"][index]
    if s.get("continuation_method") not in ("lf_protected","lf_guide") or not C.uses_continuity(p,index):
        raise ValueError("AUTO requires native Native Extend")
    if seg.get("pin") or seg.get("freeze"):raise ValueError("Do not change an accepted take")
    if C.frames_for_latent(previous["v"].shape[2])!=p["segments"][index-1]["frames"]:
        raise ValueError("Previous take length differs from plan")
    report=choose(previous["v"],previous.get("a"),profile,visible_frames,C.audio_lock_overlap(p))
    n=report["selected_frames"]
    seg.update(overlap_blocks=C.LF_NATIVE_FIVE if n==5 else (n-5)//17,
               frames=int(visible_frames)+n,lf_auto_profile=profile)
    assert C.plan(p)[index]["overlap"]==n
    return p,report


def resolve_saved(project,index,profile):
    """Editor preflight for one ungenerated Extend. Read accepted predecessor only."""
    import re,json
    from pathlib import Path
    import folder_paths
    from .h3s_cache_validation import load_av_cache
    p=C.normalize_project(project)
    s=p["settings"]
    if s.get("continuation_method")!="lf_guide" or s.get("final_mode")!="full" or s.get("quality")!="final" or s.get("piflow_steps"):
        raise ValueError("AUTO editor pilot: Guide, single pass, no pi")
    if not isinstance(index,int) or index<1 or index>=len(p["segments"]):
        raise ValueError("Select an Extend after a completed take")
    target=p["segments"][index];prev=p["segments"][index-1]
    if target.get("link")!="extend" or target.get("pin") or target.get("freeze") or target.get("locked") or target.get("result") or target.get("takes"):
        raise ValueError("AUTO only changes a new ungenerated Extend")
    if not re.fullmatch(r"[a-zA-Z0-9_\-]{1,160}",str(p["id"])):
        raise ValueError("Invalid project id")
    res=prev.get("result") or {}
    key=str(res.get("seg_key") or res.get("key") or "")
    if not re.fullmatch(r"[a-fA-F0-9]{16,64}",key):
        raise ValueError("Missing accepted predecessor key")
    directory=Path(folder_paths.get_output_directory())/"h3labstudio"/p["id"]
    td=directory/"takes"/key
    recipe=json.loads((td/"recipe.json").read_text(encoding="utf-8"))
    if recipe.get("key")!=key or recipe.get("seg")!=index-1 or recipe.get("seg_id")!=prev["id"] or recipe.get("kind")!="full":
        raise ValueError("Predecessor take does not match project/segment")
    parts=recipe.get("parts") or {}
    if list(parts.get("wh") or [])!=list(C.resolution(s)) or parts.get("frames")!=prev["frames"]:
        raise ValueError("Predecessor resolution or frame count differs")
    if parts.get("handover") and parts.get("handover")!="lf_native_guide_v1":
        raise ValueError("Predecessor was generated with another continuation method")
    lat=td/"latent.pt"
    if not lat.is_file():
        lat=directory/"cache"/f"seg_{key}.pt"
    av=load_av_cache(str(lat),require_audio=True)
    before=C.plan(p);visible=before[index]["frames"]-before[index]["overlap"]
    q,report=resolve_next(p,index,av,profile,visible)
    after=C.plan(q)
    if len(before)!=len(after) or any(x["end"]!=y["end"] for x,y in zip(before,after)):
        raise ValueError("AUTO would alter timeline duration; no change applied")
    return {"segment":{k:q["segments"][index][k] for k in ("frames","overlap_blocks","lf_auto_profile")},"report":report}
