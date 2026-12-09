"""Conservative physical removal of an inactive, unreferenced take."""
import copy
import json
import re
import shutil
import stat
from pathlib import Path
from . import h3s_library as lib

KEY = re.compile(r"[0-9a-f]{16,64}")
TAKE_FILE = re.compile(r"(?:latent\.pt|latent\.safetensors|recipe\.json|audio\.pt|m_\d+x\d+\.mp4(?:\.json)?|m_\d+x\d+_last\.pt)")


def ordinary(p, directory=False):
    st = p.lstat()
    return not stat.S_ISLNK(st.st_mode) and not (getattr(st,"st_file_attributes",0)&0x400) and (stat.S_ISDIR(st.st_mode) if directory else stat.S_ISREG(st.st_mode))


def mentions(value, key):
    if isinstance(value, dict):
        return any(mentions(k,key) or mentions(v,key) for k,v in value.items())
    if isinstance(value, list):
        return any(mentions(v,key) for v in value)
    if isinstance(value,str):
        return bool(re.search(r"(?<![0-9a-f])"+key+r"(?![0-9a-f])",value))
    return False


def without_take(project, segment_id, take_id, key):
    p=copy.deepcopy(project)
    for seg in p.get("segments",[]):
        if seg.get("id") != segment_id:continue
        if seg.get("active_take")==take_id or mentions(seg.get("pin"),key) or mentions(seg.get("result"),key):
            raise ValueError("Take is active, pinned or used by the current segment")
        takes=seg.get("takes",[])
        found=[t for t in takes if t.get("id")==take_id]
        if found and (len(found)!=1 or found[0].get("key")!=key):
            raise ValueError("Take identity changed")
        seg["takes"]=[t for t in takes if t.get("id")!=take_id]
    return p


def remove(project, segment_id, take_id):
    pid=project.get("id")
    if not isinstance(pid,str) or lib.clean_id(pid)!=pid:raise ValueError("Invalid project ID")
    matches=[t for s in project.get("segments",[]) if s.get("id")==segment_id for t in s.get("takes",[]) if t.get("id")==take_id]
    if len(matches)!=1:raise ValueError("Take not found")
    key=matches[0].get("key")
    if not isinstance(key,str) or not KEY.fullmatch(key):raise ValueError("Unsupported take key")
    d=Path(lib.project_root(pid))
    if not ordinary(d,True):raise ValueError("Unsafe project folder")
    # Reject any other live references, including from pinned, frozen, region or derived takes.
    if mentions(without_take(project,segment_id,take_id,key),key):
        raise ValueError("Take is referenced elsewhere in this project")
    with lib._LOCK:
        for path in Path(lib.projects_dir()).glob("*.json"):
            saved=json.loads(path.read_text(encoding="utf8")).get("project")
            if not isinstance(saved,dict):raise ValueError("Cannot verify saved project references")
            if saved.get("id")==pid:
                saved=without_take(saved,segment_id,take_id,key)
            if mentions(saved,key):raise ValueError("Take is still referenced by a saved project")
        for parent in (d/"frozen",d/"takes",d/"cache"):
            if parent.exists() and not ordinary(parent,True):raise ValueError("Unsafe cache folder")
        frozen=d/"frozen"
        if frozen.exists() and any(key in str(p.relative_to(frozen)) for p in frozen.rglob("*")):
            raise ValueError("Frozen take media must be retained")
        takes=d/"takes"
        for other in takes.iterdir() if takes.exists() else []:
            if other.name==key:continue
            if not ordinary(other,True):raise ValueError("Cannot verify another take directory")
            recipe=other/"recipe.json"
            if not recipe.is_file():raise ValueError("Another take has no dependency recipe; keep files")
            if not ordinary(recipe):raise ValueError("Unsafe recipe")
            if mentions(json.loads(recipe.read_text(encoding="utf8")),key):
                raise ValueError("Another take depends on this take")
        idx=lib._read_json(lib.gallery_file(str(d)),{"v":1,"items":{}})
        eid="seg_"+key
        entry=idx.get("items",{}).get(eid,{})
        if entry.get("fav") or entry.get("frozen"):raise ValueError("Favorite or frozen gallery item is protected")
        for k,v in idx.get("items",{}).items():
            if k!=eid and mentions(v,key):raise ValueError("Another gallery item refers to this take")
        td=takes/key
        files=[]
        if td.exists():
            if not ordinary(td,True):raise ValueError("Unsafe take directory")
            for f in td.iterdir():
                if not ordinary(f) or not TAKE_FILE.fullmatch(f.name):
                    raise ValueError("Unknown take file; keep files: "+f.name)
                files.append(f)
        for f in [d/("seg_"+key+".mp4"),d/("seg_"+key+"_poster.jpg"),
                  d/("seg_"+key+"_tiles.jpg"),d/"cache"/("seg_"+key+".pt")]:
            if f.exists():
                if not ordinary(f):raise ValueError("Unsafe take file")
                files.append(f)
        # No wildcard deletion. Refuse derived files whose ownership cannot be proven.
        unexpected=[f for f in d.glob("seg_"+key+"*") if f not in files]
        if unexpected:raise ValueError("Derived take files require separate review")
        if not files:raise FileNotFoundError("No matching take files found")
        # Rename all known files into a same-volume trash first; restore on rename failure.
        import uuid
        trash=d/(".take-trash-"+uuid.uuid4().hex)
        trash.mkdir()
        moved=[]
        try:
            for i,f in enumerate(files):
                target=trash/str(i)
                f.rename(target);moved.append((f,target))
            if td.exists():td.rmdir()
            idx.get("items",{}).pop(eid,None)
            lib._write_json(lib.gallery_file(str(d)),idx)
        except Exception:
            if any(f.parent==td for f,_ in moved):td.mkdir(exist_ok=True)
            for f,t in reversed(moved):
                if t.exists():t.rename(f)
            trash.rmdir()
            raise
        # The user explicitly requested physical removal. Hardlinks elsewhere are untouched.
        total=sum(t.stat().st_size for _,t in moved)
        try:
            shutil.rmtree(trash)
        except OSError:
            return {"removed":len(moved),"logical_bytes":total,"cleanup_pending":True}
        return {"removed":len(moved),"logical_bytes":total,"cleanup_pending":False}
