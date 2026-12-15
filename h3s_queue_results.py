"""Durable receipts for headless project queue runs. Only committed takes are recorded."""
import copy
import json
import re
import time
from pathlib import Path
from . import h3s_library as L

SNAP_KEYS=("prompt","refs","refs_manual_order","voice_bindings","cards","frames","overrides","link","upscale","model_preset")
KINDS=("draft","refine","full")

def _dir(pid):
    return Path(L.project_root(pid))/"_queue_results"

def _file_ok(pid,ref):
    if not isinstance(ref,dict) or ref.get("type")!="output":return False
    try:
        root=Path(L.project_root(pid)).resolve()
        path=(Path(L._out())/str(ref.get("subfolder") or "")/str(ref.get("filename") or "")).resolve()
        return path.is_relative_to(root) and path.is_file() and path.stat().st_size>0
    except (OSError,ValueError):return False

def receipts(pid):
    if not isinstance(pid,str) or L.clean_id(pid)!=pid:return []
    with L._LOCK:
        out=[]
        for path in sorted(_dir(pid).glob("*.json"),key=lambda x:x.stat().st_mtime)[-30:]:
            rec=L._read_json(str(path),None)
            if not isinstance(rec,dict) or (rec.get("project") or {}).get("id")!=pid:continue
            rec["results"]=[r for r in rec.get("results",[]) if _file_ok(pid,r.get("video"))]
            if rec["results"]:out.append(rec)
        return out

def _shape(project):
    from . import h3s_core as C
    p=C.normalize_project(project)
    # Conservative server-side equality. UI uses per-clip signatures for
    # non-generative edits or partial matches. Never replace user inputs.
    p={k:copy.deepcopy(p.get(k)) for k in ("settings","segments","assets","audio","cards","model_presets","regions","end","end_mode")}
    for seg in p["segments"]:
        for k in ("takes","active_take","result","approved","color","name"):seg.pop(k,None)
    return p

def merge(project,records):
    """Attach only exact snapshot matches, retaining existing user-selected takes."""
    from . import h3s_core as C
    pid=project.get("id")
    if not pid:return 0
    count=0
    for rec in records:
        source=rec.get("project") or {}
        if source.get("id")!=pid or _shape(project)!=_shape(source):continue
        snap=C.normalize_project(source)
        sigs=rec.get("sigs") or {}
        for res in rec.get("results") or []:
            i=res.get("index")
            if type(i) is not int or not 0<=i<len(project.get("segments",[])):continue
            kind=res.get("kind")
            arr=sigs.get(kind,[])
            if i>=len(arr) or not arr[i] or not res.get("key") or not _file_ok(pid,res.get("video")):continue
            seg=project["segments"][i];orig=snap["segments"][i]
            if seg.get("id")!=orig.get("id") or seg.get("freeze") or seg.get("pin"):continue
            old=seg.get("result") or {}
            if old.get("video"):continue # never replace an existing active selection
            takes=seg.get("takes") or []
            t=next((x for x in takes if x.get("key")==res["key"]),None)
            result=copy.deepcopy(res);sig=arr[i]
            if t is None:
                t={"id":"tq_"+str(res["key"]),"key":res["key"],"sig":sig,"seed":res.get("seed"),
                   "created":res.get("created") or int(time.time()),
                   "snap":{k:copy.deepcopy(orig.get(k)) for k in SNAP_KEYS},
                   "psnap":{"settings":copy.deepcopy(snap["settings"]),"mp":copy.deepcopy(C.segment_preset(snap,i)),"prev":arr[i-1] if i else None},
                   "result":result}
                takes.append(t)
            else:t.update(result=result,sig=sig)
            seg["takes"]=takes[-C.MAX_TAKES:];seg["active_take"]=t["id"]
            seg["result"]={**result,"sig":sig}
            count+=1
    return count

def record(project,node_id,res):
    if not str(node_id or "").startswith("h3lab-project-"):return
    p=json.loads(project) if isinstance(project,str) else copy.deepcopy(project)
    pid=p.get("id");token=(p.get("run") or {}).get("client_token")
    if not isinstance(pid,str) or L.clean_id(pid)!=pid or not re.fullmatch(r"[A-Za-z0-9_-]{1,80}",str(token or "")):return
    if not _file_ok(pid,res.get("video")):return
    sigs=p.pop("queue_sigs",{})
    p.pop("assistant",None) # never store credentials in the receipt
    with L._LOCK:
        path=_dir(pid)/(token+".json")
        rec=L._read_json(str(path),None) or {"project":p,"token":token,"sigs":sigs,"created":int(time.time()),"results":[]}
        rec["results"]=[x for x in rec["results"] if x.get("index")!=res.get("index")]+[copy.deepcopy(res)]
        rec["results"].sort(key=lambda x:x.get("index",0))
        L._write_json(str(path),rec)
        saved=L.project_find(pid)
        if saved and merge(saved["project"],[rec]):
            meta=saved["meta"];meta["done"]=sum(bool((s.get("result") or {}).get("video")) for s in saved["project"]["segments"])
            if not meta.get("poster"):meta["poster"]=next(((s.get("result") or {}).get("poster") for s in saved["project"]["segments"] if (s.get("result") or {}).get("poster")),None)
            L._write_json(str(Path(L.projects_dir())/(pid+".json")),saved)
