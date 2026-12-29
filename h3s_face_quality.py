"""Optional local face-appearance similarity for generated characters.

No identity lookup, no model download, no automatic approval. Model weights require
appropriate rights; InsightFace's distributed pretrained weights are research-only.
"""
from pathlib import Path
import numpy as np

def compare(reference, candidates):
    a=np.asarray(reference,dtype=np.float32).reshape(-1)
    if not np.isfinite(a).all() or np.linalg.norm(a)<1e-8: raise ValueError("Invalid reference embedding")
    scores=[]
    for candidate in candidates:
        b=np.asarray(candidate,dtype=np.float32).reshape(-1)
        if b.shape!=a.shape or not np.isfinite(b).all() or np.linalg.norm(b)<1e-8: continue
        scores.append(round(float(np.clip(np.dot(a,b)/(np.linalg.norm(a)*np.linalg.norm(b)),-1,1)),4))
    return sorted(scores,reverse=True)

def _engine():
    import folder_paths
    from insightface.app import FaceAnalysis
    root=Path(folder_paths.models_dir)/"insightface"
    pack=root/"models"/"buffalo_l"
    if not all((pack/n).is_file() for n in ("det_10g.onnx","w600k_r50.onnx")):
        raise ValueError("Local buffalo_l detector and recognizer required; no automatic download")
    app=FaceAnalysis(name="buffalo_l",root=str(root),allowed_modules=["detection","recognition"],providers=["CPUExecutionProvider"])
    app.prepare(ctx_id=-1,det_size=(640,640))
    return app

def audit(path,p,s,duration,asset_id):
    from . import h3s_projfiles as pf
    from PIL import Image,ImageOps
    import av
    asset=next((a for a in p.get("assets",[]) if a.get("id")==asset_id and asset_id in s.get("refs",[]) and (a.get("category")=="character" or a.get("memory",{}).get("role")=="identity")),None)
    if not asset: raise ValueError("Choose a connected single-face character image")
    ref=pf.ref_path(asset)
    if not ref or Path(ref).suffix.lower() not in (".png",".jpg",".jpeg",".webp") or not Path(ref).is_file():
        raise ValueError("Reference image unavailable")
    # Resolve symlinks before opening.
    roots=pf._roots()
    if not Path(ref).resolve().is_relative_to(Path(roots[asset.get("type") or "input"]).resolve()):
        raise ValueError("Reference is outside the permitted root")
    app=_engine()
    with Image.open(ref) as im:
        im=ImageOps.exif_transpose(im).convert("RGB")
        im.thumbnail((1600,1600))
        faces=app.get(np.ascontiguousarray(np.asarray(im)[:,:,::-1]))
    if len(faces)!=1: raise ValueError("Reference must contain exactly one detectable face; use a portrait, not a character sheet")
    reference=faces[0].embedding
    times=[duration*f for f in (.08,.28,.5,.72,.92)]
    rows=[]
    with av.open(str(path)) as c:
        st=c.streams.video[0];start=float((st.start_time or 0)*st.time_base)
        for frame in c.decode(st):
            if frame.pts is None:continue
            t=max(0.,float(frame.pts*st.time_base)-start)
            if t<times[len(rows)]-1e-6:continue
            im=frame.to_image().convert("RGB");im.thumbnail((1600,1600))
            found=app.get(np.ascontiguousarray(np.asarray(im)[:,:,::-1]))
            scores=compare(reference,[f.embedding for f in found])
            rows.append({"time":round(t,3),"faces":len(found),"scores":scores,"best":scores[0] if scores else None})
            if len(rows)==len(times):break
    valid=[r["best"] for r in rows if r["best"] is not None and r["faces"]==1]
    return {"status":"measured" if valid else "unverified","reference":asset["name"],"reference_id":asset_id,
            "model":"buffalo_l","device":"cpu","frames":rows,"single_face_median":round(float(np.median(valid)),4) if valid else None,
            "note":"Cosine similarity, not identity probability. Multiple faces are ambiguous; no face is unverified. No acceptance threshold; stylized faces may fail."}
