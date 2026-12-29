"""Frame-locked edits. Absolute coordinates are never shifted to force an anchor."""
import os
import torch
from . import h3s_core as core


class Incompatible(ValueError):
    pass


def read(path):
    if not os.path.isfile(path):
        raise Incompatible("missing AV checkpoint")
    try:
        return torch.load(path, weights_only=True, map_location="cpu", mmap=True)
    except (RuntimeError, TypeError, ValueError) as exc:
        raise Incompatible("checkpoint does not support mapped reads") from exc


def sliced(items, indices, paths, start, length, audio_start, audio_length, wh):
    """Match chain_latents' overlap removal without concatenating whole takes."""
    vp, ap, vi, ai = [], [], 0, 0
    prev = None
    for i in indices:
        it = items[i]
        n = core.latent_t(it["frames"])
        ov = it["overlap"] if prev is not None else 0
        drop = core.latent_t(ov) if ov else 0
        adrop = max(0, prev - core.audio_len(items[i-1]["frames"] - ov)) if ov else 0
        end = vi + n - drop
        # Audio token counts can differ by one between checkpoints.
        data = read(paths(i))
        v, a = data.get("v"), data.get("a")
        if not isinstance(v, torch.Tensor) or v.ndim != 5 or v.shape[2] != n or not isinstance(a, torch.Tensor) or a.ndim != 4:
            raise Incompatible("AV shape")
        if (v.shape[-1]*16, v.shape[-2]*16) != tuple(wh):
            raise Incompatible("canvas mismatch")
        prev = a.shape[-1]
        aend = ai + prev - adrop
        lo, hi = max(start, vi), min(start+length, end)
        if hi > lo:
            vp.append(v[:, :, drop+lo-vi:drop+hi-vi].float().clone())
        lo, hi = max(audio_start, ai), min(audio_start+audio_length, aend)
        if hi > lo:
            ap.append(a[..., adrop+lo-ai:adrop+hi-ai].float().clone())
        vi, ai = end, aend
        if vi >= start+length and ai >= audio_start+audio_length:
            break
    if not vp or not ap:
        raise Incompatible("empty slice")
    v, a = torch.cat(vp, 2), torch.cat(ap, -1)
    if v.shape[2] != length or not 0 <= audio_length-a.shape[-1] <= 1:
        raise Incompatible("incomplete anchor")
    if not torch.isfinite(v).all() or not torch.isfinite(a).all():
        raise Incompatible("nonfinite anchor")
    return v, torch.nn.functional.pad(a, (0, audio_length-a.shape[-1]))


def source(items, win, paths, wh, history=0):
    t, n = win["latent_t"], core.audio_len(win["frames"])
    if win.get("mode") != "bridge":
        off = core.audio_len(win["ws"]-win["chain"][0])
        extra = min(off, history)
        v, a = sliced(items, range(win["i0"], max(win["segs"])+1), paths,
                      win["lat0"], t, off-extra, n+extra, wh)
        head = core.audio_len(win["head"])
        return v, a[..., extra:], (a[..., :extra+head], extra) if extra and head else None
    if not win["head_blocks"] or win["to_end"] or win["tail"] < 5:
        raise Incompatible("two clean ends required")
    def edge(first, stop, steps, tokens):
        chain = next((x for x in core.scene_chains(items) if x[0] <= first and stop <= x[1]), None)
        if not chain or (first-chain[0]) % 17:
            raise Incompatible("cut is off the saved H3 grid")
        offset = first-chain[0]
        if (offset-(first-win["ws"])) % 3:
            raise Incompatible("audio phase mismatch")
        return sliced(items, range(chain[2], chain[3]+1), paths, offset//17*5,
                      steps, core.audio_len(offset), tokens, wh)
    hv, tv = 5*win["head_blocks"], core.latent_t(win["tail"])
    ha, ta = core.audio_len(win["head"]), n-core.audio_len(win["b"]-win["ws"])
    if t-hv-tv < 5 or n <= ha+ta:
        raise Incompatible("anchors overlap")
    lv, la = edge(win["ws"], win["a"], hv, ha)
    rv, ra = edge(win["b"], win["we"], tv, ta)
    v = lv.new_zeros((*lv.shape[:2], t, *lv.shape[3:]))
    a = la.new_zeros((*la.shape[:-1], n))
    v[:, :, :hv], v[:, :, -tv:] = lv, rv
    a[..., :ha], a[..., -ta:] = la, ra
    return v, a, None


def overlay(block, offset, edits):
    """Splice only the requested frame range into the current FFmpeg batch."""
    result = block
    for a, b, frames in edits:
        lo, hi = max(a, offset), min(b, offset+len(block))
        if hi > lo:
            if result is block:
                result = block.clone()
            result[lo-offset:hi-offset] = frames[lo-a:hi-a].to(block)
    return result

def generate(plan, sources, proj, kind, models, vae, audio_vae, audio_z, coverage,
             width, height, directory, sub, notify, progress, fps):
    import time
    import comfy.model_management as mm
    from . import h3s_gen as gen, h3s_region as region, h3s_store as store, h3s_seams as seams
    from . import h3s_atomic as atomic
    from .h3s_cache_validation import load_av_cache
    rg, win = plan["rg"], plan["win"]
    i = max(0, win["seg"])
    settings = proj["settings"]
    retry_info=None
    if plan["cached"]:
        saved = load_av_cache(plan["pt"])
        retry_info=saved.get("bridge_retry")
        v, a = saved["v"], saved["a"]
    else:
        refs = [gen.load_asset_image(x) for x in core.region_refs(proj, rg)]
        model, clip = models(i)
        preview = gen.LivePreview(notify, model, i, settings=settings, audio_vae=None, out_dir=directory, sub=sub)
        sv, sa, context = sources[0]
        refine = None
        if plan.get("dkey"):
            draft_path = os.path.join(directory, "cache", "region_"+plan["dkey"]+".pt")
            if os.path.isfile(draft_path) and settings.get("use_cache", True):
                draft = load_av_cache(draft_path)
                dv, da = draft["v"], draft["a"]
            else:
                notify("phase", seg=i, phase="region_draft", region=rg["id"])
                dv, da = region.sample_region(model, clip, vae, proj, rg, win, *sources[1][:2],
                    "draft", refs, sources[1][2], audio_z, coverage, progress, preview)
                atomic.save_torch({"v": dv, "a": da}, draft_path)
            method = settings.get("upscale_method", "learned")
            pixels = None if method == "learned" else gen.decode_video(vae, dv.to(mm.intermediate_device()))
            up = gen.upscale_video_latent(vae, dv, width, height, method, frames=pixels,
                                          model=settings.get("upscale_model") or None)
            refine = up, da
        notify("phase", seg=i, phase="region", region=rg["id"])
        mode = "full" if kind == "refine" and not refine else kind
        v, a = region.sample_region(model, clip, vae, proj, rg, win, sv, sa, mode, refs,
            None if refine else context, audio_z, coverage, progress, preview, refine=refine)
        if rg.get("bridge_retry") and win.get("mode")=="bridge":
            from . import h3s_studio15 as ext
            def rank(vv):
                fr=gen.decode_video(vae,vv.to(mm.intermediate_device()))
                if len(fr)!=win["frames"]: raise ValueError("Bridge retry extent mismatch")
                scores=seams.span_seams(fr,win["a"]-win["ws"],win["b"]-win["ws"])
                del fr
                return ext.bridge_rank(scores),ext.bridge_should_retry(scores)
            first,needs=rank(v)
            retry_info={"first":first,"attempted":False,"selected":1}
            if needs:
                mm.throw_exception_if_processing_interrupted()
                retry_rg=dict(rg,seed=(int(rg["seed"])+1)%(2**53-1))
                notify("warn",msg="Native Bridge: sharp seam; trying one alternative seed.")
                retry_info["attempted"]=True
                try:
                    vv,aa=region.sample_region(model,clip,vae,proj,retry_rg,win,sv,sa,mode,refs,
                        None if refine else context,audio_z,coverage,progress,preview,refine=refine)
                    second,_=rank(vv)
                    retry_info["second"]=second
                    if second is not None and second<first:
                        v,a=vv,aa
                        retry_info["selected"]=2
                except Exception as exc:
                    mm.throw_exception_if_processing_interrupted()
                    retry_info["error"]=str(exc)[:240]
                    gen.log("Native Bridge alternative failed; retained first candidate")
        atomic.save_torch({"v":v, "a":a, "win":{k:win[k] for k in ("ws","a","b","we","to_end")},**({"bridge_retry":retry_info} if retry_info is not None else {})}, plan["pt"])
    mm.throw_exception_if_processing_interrupted()
    key = "r"+plan["key"]
    frames = store.load_master(directory, key, v)
    if frames is None:
        frames = gen.decode_video(vae, v.to(mm.intermediate_device()))
        if len(frames) != win["frames"]:
            raise ValueError("Unexpected native window frame count")
        store.save_master(directory, key, v, frames, fps)
    audio = gen.decode_audio(audio_vae, a.to(mm.intermediate_device()), normalize=False) if audio_vae is not None else None
    wave = (audio["waveform"][0].cpu(), audio["sample_rate"]) if audio else None
    if wave:
        store.save_wave(directory,key,*wave)
    info = gen.segment_media(directory,sub,key,frames,a,audio_vae,None,proj,{"frames":len(frames)},fps,
                             wave=lambda:wave)
    if not os.path.isfile(os.path.join(directory, info["video"]["filename"])):
        raise RuntimeError("Region preview encoding failed")
    start, stop = win["a"]-win["ws"], win["b"]-win["ws"]
    scores = seams.span_seams(frames,start,stop,0,*(wave or (None,None)),fps,
                              head=start>0,tail=stop<len(frames))
    for side, score in scores.items():
        score["at"] += win["ws"]
        gen.log(f"Native edit {side}: {score['verdict']} x{score['ratio']:.2f}")
    info.update(region=rg["id"], key=plan["key"], cached=plan["cached"], frames=len(frames),
                kind=kind, generated=True, mode=core.span_kind(win), seams=scores,
                native_edit=True, keep_audio=rg.get("keep_audio",False), up=None,
                seed=rg["seed"], wh=[width,height],created=int(time.time()),
                **{k:win[k] for k in ("ws","a","b","we")})
    if retry_info is not None:
        info["bridge_retry"]=retry_info
    return frames, audio, v, a, info

class WindowFrames:
    """Load at most the edit currently passing through the FFmpeg writer."""
    def __init__(self, directory, key, v, win):
        self.directory, self.key, self.v, self.win = directory, key, v, win
        self.frames = None

    def __getitem__(self, sl):
        from . import h3s_store as store
        if self.frames is None:
            self.frames = store.load_master(self.directory, self.key, self.v)
            if self.frames is None or len(self.frames) != self.win["frames"]:
                raise Incompatible("missing native master")
        start = self.win["a"] - self.win["ws"]
        part = self.frames[start+sl.start:start+sl.stop]
        if sl.stop >= self.win["b"]-self.win["a"]:
            self.frames = None
        return part


def attach(plan, edits, directory):
    from . import h3s_store as store
    plan["edits"], plan["edit_audio"] = [], []
    for rp in edits:
        win, key = rp["win"], "r"+rp["key"]
        v = read(rp["pt"])["v"]
        if (v.shape[-1]*16, v.shape[-2]*16) != (plan["width"],plan["height"]):
            raise Incompatible("edit canvas changed")
        if not os.path.isfile(store.readable_master_path(directory,key,plan["width"],plan["height"])):
            raise Incompatible("missing region master")
        plan["edits"].append((win["a"],win["b"],WindowFrames(directory,key,v,win)))
        if not rp["rg"].get("keep_audio"):
            wave = store.load_wave(directory,key)
            if wave is None or wave[1] != plan["rate"]:
                raise Incompatible("missing or incompatible region audio")
            plan["edit_audio"].append((win,wave[0]))
        plan["tag"] += "|native-v1:" + key + ":" + str(win["ws"])


def mixed(plan, sound):
    from . import h3s_region as region
    for win, wave in plan.get("edit_audio", []):
        pcm = region.splice_audio(sound["waveform"][0],sound["sample_rate"],wave,win,plan["fps"],{})
        sound = dict(sound,waveform=pcm[None])
    return sound

def edge_scores(frames, win, items, directory, keys, fps, scores):
    """Compare the actual outside neighbours, including an edit at a scene cut."""
    from . import h3s_media as media, h3s_store as store, h3s_seams as seams, h3s_gen as gen
    for side, at in (("head",win["a"]),("tail",win["b"])):
        probe = at-1 if side=="head" else at
        it = next((it for it in items if it["start"]+it["overlap"] <= probe < it["end"]),None)
        if it is None:
            continue
        try:
            w,h = int(frames.shape[2]),int(frames.shape[1])
            path = store.readable_master_path(directory,keys[it["index"]],w,h)
            if not os.path.isfile(path):
                continue
            index = at-it["start"]
            indices = (range(max(it["overlap"],index-12),index) if side=="head"
                       else range(index,min(index+12,it["frames"])))
            outside = torch.from_numpy(media.sample_video_frames(path,[i/fps for i in indices],w,h)).float()/255
            inside = frames[win["a"]-win["ws"]:win["b"]-win["ws"]]
            result = seams.rate_video(outside,inside[:12]) if side=="head" else seams.rate_video(inside[-12:],outside)
            if result:
                scores[side] = dict(scores.get(side,{}),**result,at=at,source="take")
        except (OSError,ValueError,RuntimeError,IndexError) as exc:
            gen.log(f"Native edit: {side} edge unavailable: {exc}")
