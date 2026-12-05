"""Experimental resumable CPU disk-backed VAE decode.
Chunks follow the 5k+2 latent / 17k+5 pixel lattice; no latent re-encode.
Chunk-local VAE context is experimental and needs visual A/B validation.
"""
import os,json,hashlib,shutil,tempfile
from pathlib import Path
import numpy as np
import torch
from . import h3s_core as C
from . import h3s_motion as M

def fingerprint(tensor):
    h=hashlib.sha256(str((tuple(tensor.shape),str(tensor.dtype))).encode())
    for i in range(0,tensor.shape[2],5):
        a=tensor[:,:,i:i+5].detach().cpu().contiguous().view(torch.uint8).numpy()
        h.update(memoryview(a).cast("B"))
    return h.hexdigest()

def chunk_ranges(t,cycles=3):
    if t<2 or (t-2)%5:raise ValueError("Disk Decode requires native 5k+2 H3 latents")
    start=0
    while True:
        stop=min(t,start+5*int(cycles)+2)
        yield start,stop
        if stop==t:return
        start=stop-2

def publish(path,obj):
    fd,tmp=tempfile.mkstemp(prefix=".decode-",suffix=".part",dir=path.parent)
    try:
        with os.fdopen(fd,"w",encoding="utf8") as f:
            json.dump(obj,f,sort_keys=True);f.flush();os.fsync(f.fileno())
        os.replace(tmp,path)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)

def decode_disk(root,decode,current,previous=None,overlap=0,cycles=0,chunk_cycles=3,progress=None,check_cancel=None):
    if not 1<=int(chunk_cycles)<=12:raise ValueError("Disk Decode invalid chunk size")
    prefix=M.context_prefix(previous,current,overlap,cycles)
    identity={"version":1,"latent":fingerprint(current),"context":fingerprint(prefix) if prefix is not None else "",
              "cycles":int(cycles),"chunk_cycles":int(chunk_cycles)}
    digest=hashlib.sha256(json.dumps(identity,sort_keys=True).encode()).hexdigest()[:20]
    folder=Path(root)/digest;folder.mkdir(parents=True,exist_ok=True)
    state_path=folder/"decode.json";data_path=folder/"frames.npy"
    ranges=list(chunk_ranges(int(current.shape[2]),chunk_cycles))
    total=C.frames_for_latent(current.shape[2])
    state=None;mapping=None;done=0
    if state_path.is_file():
        state=json.loads(state_path.read_text(encoding="utf8"))
        if state.get("identity")!=identity:raise ValueError("Disk Decode identity mismatch")
        done=int(state["done"])
        if not 0<=done<=len(ranges):raise ValueError("Disk Decode invalid checkpoint")
        mapping=np.load(data_path,mmap_mode="r+",allow_pickle=False)
        if list(mapping.shape)!=state["shape"] or mapping.dtype!=np.float32 or mapping.shape[0]!=total:
            raise ValueError("Disk Decode corrupted checkpoint")
    for j,(start,stop) in enumerate(ranges):
        if j<done:continue
        if check_cancel:check_cancel()
        v=current[:,:,start:stop]
        if start:
            # At least one full history cycle for interior decode. The first
            # 5 pixels overlap the already committed previous chunk.
            fr=M.decode_context(decode,v,current[:,:,:start+2],5,max(1,int(cycles)))
            fr=fr[5:]
            at=17*(start//5)+5
        else:
            fr=M.decode_context(decode,v,previous,overlap,cycles)
            at=0
        if fr.ndim!=4 or fr.shape[-1]!=3 or not torch.isfinite(fr).all():
            raise ValueError("Disk Decode invalid RGB frame batch")
        n=len(fr)
        if at+n!=C.frames_for_latent(stop):raise ValueError("Disk Decode frame grid mismatch")
        if mapping is None:
            shape=(total,*fr.shape[1:])
            required=int(np.prod(shape))*4
            if shutil.disk_usage(folder).free<required+64*1024**2:
                raise OSError("Disk Decode: insufficient disk space for float32 frame cache")
            mapping=np.lib.format.open_memmap(data_path,mode="w+",dtype=np.float32,shape=shape)
            state={"identity":identity,"shape":list(shape),"done":0}
        if tuple(fr.shape[1:])!=tuple(mapping.shape[1:]):raise ValueError("Disk Decode canvas changed")
        mapping[at:at+n]=fr.detach().cpu().float().numpy()
        mapping.flush()
        with data_path.open("r+b") as f:os.fsync(f.fileno())
        state["done"]=j+1
        publish(state_path,state)
        del fr,v
        if progress:progress(j+1,len(ranges))
    del mapping
    # Copy-on-write protects the resume cache from later RGB postprocessing.
    return torch.from_numpy(np.load(data_path,mmap_mode="c",allow_pickle=False))
