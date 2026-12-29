"""Studio 1.5 inspired, independent Lab contracts and bounded post-generation evidence.
All observations are advisory; no model, project, media or take is modified here.
"""
from fractions import Fraction
import math
import re

PIN_FRAMES = 39
PIN_AUDIO_STEPS = 65
PIN_SAMPLE_RATE = 32000
QUIET_MARGIN = .5
DIALOGUE = re.compile(r"<d\b[^>]*>.*?</d\s*>", re.I | re.S)
TIMED = re.compile(r"(?im)^\s*At\s+(\d+(?:\.\d+)?)\s*s\s*:")
SPAN = re.compile(r"(?im)^\s*From\s+(\d+(?:\.\d+)?)\s*s?\s+to\s+(\d+(?:\.\d+)?)\s*s\s*:([^\n]*)")


def exact_samples(frames, rate=PIN_SAMPLE_RATE, fps=24):
    return round(Fraction(int(frames)*int(rate), int(fps)))


def concat_durations(frame_counts, fps):
    """ffconcat microsecond durations, rounded cumulatively, no incremental drift."""
    result = []
    end = total = 0
    for frames in frame_counts:
        if int(frames) <= 0:
            raise ValueError("Invalid segment frame extent")
        total += int(frames)
        nxt = round(Fraction(total*1000000, int(fps)))
        result.append(f"{(nxt-end)//1000000}.{(nxt-end)%1000000:06d}")
        end = nxt
    return result


def continuity_issues(plan, prompts, *, song=False):
    """Bounded, literal diagnostics only: explicit time cues, not guessed speech durations."""
    beats=plan.get("beats", [])
    out=[]
    for i, (beat, prompt) in enumerate(zip(beats,prompts)):
        if not isinstance(prompt,str): continue
        overlap=int(beat.get("overlap") or 0)
        if song: continue  # locked song timing already has its own exact validator
        text=prompt
        matches=list(TIMED.finditer(text))
        duration=float(beat.get("frames",0))/24
        next_extend=i+1<len(beats) and bool(beats[i+1].get("overlap"))
        for j,m in enumerate(matches):
            t=float(m[1])
            block=text[m.end():matches[j+1].start() if j+1<len(matches) else len(text)]
            if not DIALOGUE.search(block): continue
            if (overlap and abs(t-overlap/24)<QUIET_MARGIN) or (next_extend and duration-QUIET_MARGIN < t < duration):
                out.append((i,"dialogue_boundary","Timed dialogue starts within 0.5 s of an Extend boundary; move cue or use an intentional Cut."))
        for interval in SPAN.finditer(text):
            start,end=float(interval[1]),float(interval[2])
            if not DIALOGUE.search(interval[3]): continue
            if (overlap and start<overlap/24<end) or (next_extend and start<duration<end):
                out.append((i,"dialogue_crosses_boundary","Explicit dialogue interval crosses the delivered Extend boundary. Move the interval or change the cut."))
        if i and overlap:
            def literal(p):
                return {" ".join(re.sub(r"^\s*\[[^]]+\]","",d[3:-4]).casefold().split()) for d in DIALOGUE.findall(p or "")}
            for dup in literal(prompts[i-1]) & literal(prompt):
                if len(dup.split())>=4:
                    out.append((i,"dialogue_repeat","Identical complete dialogue crosses Extend; review intentional repetition."))
                    break
    return out


def rerun_dependencies(items, changed):
    """Dependency closure: Extend descendants until next independent cut; no media mutation."""
    changed=set(changed)
    affected=set()
    carry=False
    for i,it in enumerate(items):
        if it.get("link")!="extend" or not it.get("overlap"):
            carry=False
        if i in changed: carry=True
        if carry: affected.add(i)
    return sorted(affected)


def checkpoint_contract(data, *, video_extent=None, audio_extent=None, canvas=None, require_audio=True):
    """Exact consumer geometry check, independent of general finite-tensor validation."""
    v,a=data["v"],data.get("a")
    if video_extent is not None and v.shape[2]!=int(video_extent):
        raise ValueError("Checkpoint video time extent mismatch")
    if canvas is not None and (v.shape[-1]*16,v.shape[-2]*16)!=tuple(canvas):
        raise ValueError("Checkpoint canvas mismatch")
    if a is None:
        if require_audio: raise ValueError("Checkpoint audio missing")
    elif audio_extent is not None and a.shape[-1]!=int(audio_extent):
        raise ValueError("Checkpoint audio time extent mismatch")
    return data


def bridge_rank(scores):
    """Worst boundary first; do not score unobserved edges as good."""
    both=[scores.get(k) for k in ("head","tail")]
    if not all(both): return None
    vals=[float(s["ratio"]) for s in both]
    if not all(math.isfinite(x) and x>=0 for x in vals): return None
    return max(vals),sum(vals)


def bridge_should_retry(scores):
    rank=bridge_rank(scores)
    return rank is not None and rank[0]>=1.8


def evidence_graph(report):
    """Merge actual per-modality observations, never invent confidence or percentages."""
    checks=[]
    for kind in ("speech","visual","face","seam"):
        data=report.get(kind)
        if not isinstance(data,dict):
            checks.append({"modality":kind,"status":"unverified"})
            continue
        status=data.get("status","observed")
        checks.append({"modality":kind,"status":status,"issues":len(data.get("issues",[])),
                       "scope":data.get("note",data.get("reason",""))})
    return {"version":1,"checks":checks,"fingerprint":report.get("fingerprint"),
            "status":"review" if any(x["status"]=="review" for x in checks) else "partial",
            "note":"Evidence only. Sampled appearance is not an identity guarantee; no automatic approval."}


def av_tail(gen, vae, audio_vae, previous, count, previous_frames, device):
    """Experimental native 39-frame RGB/PCM re-encoding for ordinary Ref2VA.
    The input is the actual prior latent checkpoint; never take a DWD/noisy latent.
    """
    from . import h3s_pi_recycle as recycle
    if count!=PIN_FRAMES or audio_vae is None:
        raise ValueError("Native AV Tail requires 39 frames and audio VAE")
    pixels=gen.decode_video(vae,previous["v"].to(device))
    if len(pixels)!=int(previous_frames):
        raise ValueError("Native AV Tail: predecessor video extent mismatch")
    v=recycle.clean_tail(vae,pixels,previous["v"],count)
    del pixels
    return v,audio_tail(gen,audio_vae,previous,count,previous_frames,device)


def audio_tail(gen,audio_vae,previous,count,previous_frames,device):
    """Re-encode only the predecessor PCM; never decode or modify its video latent."""
    import torch
    if count!=PIN_FRAMES or audio_vae is None or previous.get("a") is None:
        raise ValueError("Native Audio Tail requires 39 frames and audio VAE")
    audio=gen.decode_audio(audio_vae,previous["a"].to(device),normalize=False)
    sr=int(audio["sample_rate"])
    full=exact_samples(previous_frames,sr)
    n=exact_samples(count,sr)
    wave=audio["waveform"]
    # H3 rounds the predecessor audio extent to whole 40 Hz tokens. Its PCM
    # can end less than one hop before the video; use actual available end.
    end=min(full,wave.shape[-1])
    if end<n or full-end>math.ceil(sr/40):
        raise ValueError("Native AV Tail: predecessor PCM too short")
    encoded=gen.encode_audio(audio_vae,{"waveform":wave[...,end-n:end].contiguous(),"sample_rate":sr}).detach().float().cpu()
    if encoded.ndim!=4 or encoded.shape[-1]!=PIN_AUDIO_STEPS or not bool(torch.isfinite(encoded).all()):
        raise ValueError("Native AV Tail: unexpected audio VAE extent")
    return encoded

def seam_audit(path, previous_path, overlap):
    """Inspect actual decoded preview boundary, never full-resolution frames in RAM."""
    import numpy as np
    import torch
    from . import h3s_media as media, h3s_seams as seams
    fps=24
    current=media.video_info(str(path),fps)
    old=media.video_info(str(previous_path),fps)
    if abs(current["src_fps"]-fps)>.01 or abs(old["src_fps"]-fps)>.01:
        return {"status":"unverified","reason":"Preview FPS is not 24"}
    n=min(48,old["frames"],current["frames"]-overlap)
    if n<3 or overlap<0:
        return {"status":"unverified","reason":"Insufficient boundary frames"}
    def grab(p,start,count):
        times=[(i+.01)/fps for i in range(start,start+count)]
        return torch.from_numpy(media.sample_video_frames(str(p),times,128,72)).float()/255
    a,b=grab(previous_path,old["frames"]-n,n),grab(path,overlap,n)
    scores=seams.rate_video(a,b,n=n)
    stats=scores.get("quality",{})
    ca=a.mean((0,1,2))
    cb=b.mean((0,1,2))
    stats["rgb_mean_step"]=[round(float(v),5) for v in (cb-ca)]
    issues=[]
    if scores["verdict"]=="hard": issues.append("Sharp visual jump")
    if stats.get("freeze_ms",0)>=500: issues.append("Possible freeze near join")
    audio=None
    if current["has_audio"] and old["has_audio"]:
        wa,sr=media.load_audio(str(previous_path))
        wb,sr2=media.load_audio(str(path))
        if sr==sr2:
            end=exact_samples(old["frames"],sr)
            start=exact_samples(overlap,sr)
            m=min(sr, end, len(wb[0])-start)
            if m>sr//5 and wa.shape[-1]>=end:
                x=torch.from_numpy(np.concatenate([wa[...,end-m:end].mean(0),wb[...,start:start+m].mean(0)]))
                audio=seams.rate_audio(x,sr,m)
                if audio and audio.get("warn"): issues.append("Abrupt local sound level change")
            if overlap:
                audio_overlap=seams.audio_overlap_probe(torch.from_numpy(wa[...,:end]),torch.from_numpy(wb),sr,overlap)
            else: audio_overlap=None
        else: audio_overlap=None
    else: audio_overlap=None
    return {"status":"review" if issues else "no_issue_observed","issues":issues,
            "video":scores,"audio":audio,"audio_overlap":audio_overlap,
            "overlap_frames":overlap,"sampled_frames_per_side":n,
            "note":"Preview-only boundary; not a proof of identity, voice or final assembly sync."}
