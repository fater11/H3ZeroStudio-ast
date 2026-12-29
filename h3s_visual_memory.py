"""Explicit visual memory capture from a saved generated take (CPU only)."""
import math
import os
import uuid
from pathlib import Path
from . import h3s_quality as qa, h3s_projfiles as pf

ROLES=("identity","wardrobe","location","prop","style")

def capture(pid,sid,key,prompt,seconds,role,note=""):
    if role not in ROLES: raise ValueError("Invalid memory role")
    if not isinstance(note,str) or len(note)>400: raise ValueError("Memory note is too long")
    if not isinstance(key,str) or not key or not isinstance(prompt,str):
        raise ValueError("Selected take and prompt required")
    t=float(seconds)
    if not math.isfinite(t) or t<0: raise ValueError("Invalid frame time")
    p,s,r,path,_,fp=qa._snapshot(pid,sid,key,prompt)
    duration,_=qa._duration(path)
    if t>=duration: raise ValueError("Frame time is outside the preview")
    import av
    chosen=None
    actual=None
    with av.open(str(path)) as c:
        st=c.streams.video[0]
        start=float((st.start_time or 0)*st.time_base)
        # Decode from the beginning for reliable clip-local timestamps (bounded previews).
        for frame in c.decode(st):
            if frame.pts is None: continue
            actual=max(0.,float(frame.pts*st.time_base)-start)
            chosen=frame
            if actual>=t-1e-6: break
        if chosen is None: raise ValueError("No timestamped video frame")
        image=chosen.to_image().convert("RGB")
    if qa._snapshot(pid,sid,key,prompt)[-1]!=fp:
        raise ValueError("Take changed during capture")
    tmp=pf.upload_tmp(pid)
    try:
        image.save(tmp,format="PNG")
        name,sub=pf.place(pid,tmp,name=f"memory_{role}_{uuid.uuid4().hex[:12]}.png",move=True)
    finally:
        if os.path.exists(tmp): os.remove(tmp)
    return {"id":"mem_"+uuid.uuid4().hex[:16],"name":f"Memory · {role} · {note.strip() or sid}",
            "file":name,"subfolder":sub,"type":"output","category":"other",
            "memory":{"role":role,"note":note.strip(),"segment":sid,"key":key,"time":round(actual,3)}}
