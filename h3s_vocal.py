"""Portable local CPU audio analysis: Whisper, GigaAM, conservative hybrid."""
import os
import json
import hashlib
import tempfile
import importlib.util
from pathlib import Path

VERSION = 8

def capabilities():
    from . import h3s_song_split as ss, h3s_gigaam as gigaam
    return {"devices":[{"id":"cpu","name":"CPU"}],"model":os.path.basename(ss.local_model_dir() or ""),
            "cpu_threads":ss._cpu_threads(),"optional":{},"models":{},
            "asr_engines":[{"id":"whisper","ready":bool(ss.local_model_dir())},
                           {"id":"gigaam","ready":gigaam.ready()},
                           {"id":"hybrid","ready":gigaam.ready() and bool(ss.local_model_dir())}]}

def cache_dir():
    from . import h3s_library
    return Path(h3s_library.projects_dir()).parent / "_vocal_cache"

def key_for(path, language, options, model):
    from . import h3s_song_split as ss
    h = hashlib.sha256()
    with open(path,"rb") as f:
        for block in iter(lambda:f.read(1024*1024),b""):
            h.update(block)
    h.update(json.dumps([VERSION,language,options,os.path.basename(model or ""),
                         ss._model_files(model) if model else [],
                         _giga_stamp(options)],sort_keys=True).encode())
    return h.hexdigest()

def read_cache(key):
    try:
        d=json.loads((cache_dir()/(key+".json")).read_text(encoding="utf8"))
        if d.get("version")==VERSION and isinstance(d.get("words"),list):
            return d
    except (OSError,ValueError):
        pass
    return None

def write_cache(key, data):
    root=cache_dir()
    root.mkdir(parents=True,exist_ok=True)
    tmp=None
    try:
        with tempfile.NamedTemporaryFile(dir=root,suffix=".tmp",delete=False,mode="w",encoding="utf8") as f:
            tmp=f.name
            json.dump({"version":VERSION,**data},f,ensure_ascii=False,allow_nan=False)
        os.replace(tmp,root/(key+".json"))
        entries=sorted(root.glob("*.json"),key=lambda x:x.stat().st_mtime,reverse=True)
        for entry in entries[256:]:
            entry.unlink(missing_ok=True)
    finally:
        if tmp and os.path.exists(tmp):
            os.unlink(tmp)

def rhythm(path):
    import numpy as np
    import librosa
    y,sr=librosa.load(path,sr=22050,mono=True)
    if not len(y):return {"bpm":0,"beats":[]}
    window=max(sr,int(len(y)/1800))
    rms=[float(np.sqrt(np.mean(np.square(y[i:i+window],dtype=np.float64)))) for i in range(0,len(y),window)]
    peak=max(rms,default=0)
    energy={"window_seconds":round(window/sr,6),"relative_db":[round(max(-80,20*np.log10(max(v,1e-12)/max(peak,1e-12))),1) if peak>1e-12 else -80.0 for v in rms]}
    if len(y)<sr*2:
        return {"bpm":0,"beats":[],"energy":energy}
    onset=librosa.onset.onset_strength(y=y,sr=sr)
    tempo,frames=librosa.beat.beat_track(onset_envelope=onset,sr=sr)
    return {"energy":energy,"bpm":round(float(np.asarray(tempo).reshape(-1)[0]),2),
            "beats":[round(float(t),3) for t in librosa.frames_to_time(frames,sr=sr)]}

def resolve_engine(language, options):
    from . import h3s_gigaam as gigaam
    engine=(options or {}).get("asr_engine","whisper")
    language=str(language or "auto").lower()
    if engine=="auto":
        return "gigaam" if language in ("ru","auto","en") and gigaam.ready() else "whisper"
    return engine if engine in ("gigaam","hybrid") else "whisper"


def model_label(engine):
    from . import h3s_song_split as ss
    from . import h3s_gigaam as gigaam
    whisper=os.path.basename(ss.local_model_dir() or "") or "Faster Whisper"
    return gigaam.NAME if engine=="gigaam" else gigaam.NAME+" + "+whisper if engine=="hybrid" else whisper


def _giga_stamp(options):
    if options.get("asr_engine") in ("gigaam","hybrid"):
        from . import h3s_gigaam as gigaam
        return gigaam.stamp()
    return None


def _norm_word(value):
    from . import h3s_song_split as ss
    return ss._norm_word(value)


def conservative_words(raw, formatted):
    """Use RAW words, extending a span only if the matching E2E word agrees."""
    from . import h3s_song_split as ss
    rows=ss.clean_words(raw,36000)
    other=ss.clean_words(formatted,36000)
    for row in rows:
        candidates=[w for w in other if _norm_word(w["word"])==_norm_word(row["word"])
                    and abs(w["start"]-row["start"])<=.20
                    and w["end"]>row["start"] and abs(w["end"]-row["end"])<=1.0]
        if candidates:
            match=min(candidates,key=lambda w:abs(w["start"]-row["start"]))
            row["start"]=min(row["start"],match["start"])
            row["end"]=max(row["end"],match["end"])
    return ss.clean_words(rows,36000)


def hybrid_words(primary, backup):
    """Only add unsupported, non-overlapping runs; conflicts stay for manual review."""
    from . import h3s_song_split as ss
    a=ss.clean_words(primary,36000)
    b=ss.clean_words(backup,36000)
    missing=[];group=[];groups=[];conflicts=0
    for w in b:
        overlapping=[x for x in a if x["start"]<w["end"]+.10 and x["end"]>w["start"]-.10]
        if overlapping:
            if not any(_norm_word(x["word"])==_norm_word(w["word"]) for x in overlapping):
                conflicts+=1
            if group:groups.append(group);group=[]
            continue
        if group and w["start"]-group[-1]["end"]>.9:groups.append(group);group=[]
        group.append(w)
    if group:groups.append(group)
    for run in groups:
        if len(run)>=2:missing.extend(run)
    return ss.clean_words(a+missing,36000),{"backup_added":len(missing),"conflicts":conflicts,
                                           "unconfirmed_singletons":sum(len(r)==1 for r in groups)}


def analyze(path, language, options, progress):
    from . import h3s_song_split as ss
    from . import h3s_gigaam as gigaam
    opts=ss.series_cpu_options(options)
    force=opts.pop("force")
    language=str(language or "auto").lower()
    engine=resolve_engine(language,opts)
    opts["asr_engine"]=engine
    model=ss.local_model_dir() if engine in ("whisper","hybrid") else None
    key=key_for(path,language,opts,model)
    if not force:
        hit=read_cache(key)
        if hit is not None:return {**hit,"cached":True}
    warnings=[];details={};lyrics="";info={}
    if engine in ("gigaam","hybrid"):
        if engine=="hybrid" and not model:raise FileNotFoundError("Hybrid requires a local Faster Whisper model.")
        g=gigaam.transcribe(path,language,lambda v:progress(v*(.5 if engine=="hybrid" else 1)),threads=min(4,ss._cpu_threads()))
        raw=g["heads"]["raw"]["words"];formatted=g["heads"]["e2e"]["words"]
        words=conservative_words(raw,formatted)
        lyrics=ss.lyrics_from_words(formatted or raw)
        details={"raw_words":len(raw),"e2e_words":len(formatted),"gigaam_seconds":g.get("seconds")}
        warnings.append("GigaAM: word boundaries and draft lyrics are ASR estimates; verify short intervals and missed singing.")
        if engine=="hybrid":
            with ss._MODEL_LOCK:
                backup=ss.transcribe_words(path,language=language,on_progress=lambda v:progress(.5+.4*v),device="cpu")
                info=dict(ss._LAST_RUN)
            words,merge=hybrid_words(words,backup);details.update(merge)
            lyrics=ss.lyrics_from_words(words)
            warnings.append("Hybrid: added %d non-overlapping Whisper words; %d differing words and %d isolated candidates require manual review."%
                            (merge["backup_added"],merge["conflicts"],merge["unconfirmed_singletons"]))
    else:
        with ss._MODEL_LOCK:
            words=ss.transcribe_words(path,language=language,on_progress=progress,device="cpu")
            info=dict(ss._LAST_RUN)
    warnings.extend(info.get("warnings",[]))
    try: music=rhythm(path)
    except Exception:
        music={"bpm":0,"beats":[]}
    progress(.97)
    result={"words":words,"activity":[],"rhythm":music,"warnings":warnings,
            "lyrics":lyrics or ss.lyrics_from_words(words),
            "model":model_label(engine),"asr_engine":engine,"asr_details":details,
            "backend":engine+" CPU","device":"cpu","compute":"int8" if engine=="whisper" else "fp32" if engine=="gigaam" else "fp32 + int8","cached":False,
            "language":info.get("language") or (language if language!="auto" else None),
            "language_probability":info.get("language_probability")}
    if words:
        try:write_cache(key,result)
        except OSError:pass
    return result
