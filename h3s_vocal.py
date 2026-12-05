"""Portable, local audio analysis for Series. Faster Whisper CPU only."""
import os
import json
import hashlib
import tempfile
import importlib.util
from pathlib import Path

VERSION = 7

def capabilities():
    from . import h3s_song_split as ss
    return {"devices":[{"id":"cpu","name":"CPU"}],"model":os.path.basename(ss.local_model_dir() or ""),
            "cpu_threads":ss._cpu_threads(),"optional":{},"models":{}}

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
                         ss._model_files(model) if model else []],sort_keys=True).encode())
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

def analyze(path, language, options, progress):
    from . import h3s_song_split as ss
    opts=ss.series_cpu_options(options)
    force=opts.pop("force")
    model=ss.local_model_dir()
    key=key_for(path,language,opts,model)
    if not force:
        hit=read_cache(key)
        if hit is not None:return {**hit,"cached":True}
    with ss._MODEL_LOCK:
        words=ss.transcribe_words(path,language=language,on_progress=progress,device="cpu")
        info=dict(ss._LAST_RUN)
    warnings=list(info.get("warnings",[]))
    try: music=rhythm(path)
    except Exception:
        music={"bpm":0,"beats":[]}
    result={"words":words,"activity":[],"rhythm":music,"warnings":warnings,
            "device":"cpu","compute":"int8","cached":False,
            "language":info.get("language") or (language if language!="auto" else None),
            "language_probability":info.get("language_probability")}
    if words:
        try:write_cache(key,result)
        except OSError:pass
    return result
