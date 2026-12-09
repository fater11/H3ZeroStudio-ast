"""Pinned, offline GigaAM-v4 RNNT worker. Never import its Transformers into ComfyUI."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time

REVISION = "9fe3ebf50c9e0cce5eed60d546938632238b6a96"
NAME = "GigaAM-v4-rnnt"
HASHES = {
    "config.json": "05bc09964ee47e29c1e926ef01d70978e3d686d102f1ca0324067bead88682ca",
    "e2e_tokenizer.model": "f547bcb38e071694ef1ddb25d9d40c86b4ab88cd0b16ab9fd52f27dd52c48e39",
    "LICENSE": "d02ed0afc408cb4ed5eb34b233096ad8c3db8b6751cd9385276a6725dbf92925",
    "model.safetensors": "2c38690c38edbd9dfc2190f1a2dacdcfbea2a692078457fc145a6034c031840a",
    "modeling_gigaam.py": "dc0b2b56e98c55dddcce2ec6400ea8df3958883a700c153a869577bcf4f52db8",
    "raw_tokenizer.model": "dcbe2598d1b374065091832970593a06065d498a43fbb1787de73e180d0556bc",
    "vad.safetensors": "fd8dfeba717992416d7f76689977c4ae9e9cc99737c1853ed625355b9f2bf692",
    "vad_config.json": "a2668614c2e0f8385115b6676c10c4cc02eb105bec4b4982582c56838c4b1141",
}
_LOCK = threading.Lock()
_VERIFIED = None

def home():
    try:
        import folder_paths
        return Path(folder_paths.models_dir)/"gigaam"
    except ImportError:
        return Path(__file__).resolve().parents[2]/"models/gigaam"

def model_path(root):
    return Path(root)/(NAME+"-"+REVISION[:8])

def stamp(root=None):
    root=Path(root or home())
    model=model_path(root)
    paths=[model/n for n in HASHES]
    paths += [root/"_runtime_tf4571"/"transformers"/"__init__.py",
              root/"_runtime_tf4571"/"huggingface_hub"/"__init__.py",
              root/"_runtime_tok0221"/"tokenizers"/"__init__.py"]
    try:
        return [REVISION,[(p.name,p.stat().st_size,p.stat().st_mtime_ns) for p in paths]]
    except OSError:
        return None

def ready():
    return stamp() is not None

def verify(root):
    global _VERIFIED
    current=stamp(root)
    if current is None:
        raise FileNotFoundError("GigaAM-v4 runtime missing. Run h3s_gigaam.py --install from the ComfyUI Python environment.")
    if current!=_VERIFIED:
        for name,expected in HASHES.items():
            with (model_path(root)/name).open("rb") as f:
                if hashlib.file_digest(f,"sha256").hexdigest()!=expected:
                    raise RuntimeError("GigaAM integrity mismatch: "+name)
        _VERIFIED=current

def transcribe(path, language, progress, threads=4):
    root=home()
    if language not in ("auto","ru","en",""):
        raise ValueError("GigaAM-v4 supports Russian and English; select Faster Whisper for other languages.")
    with _LOCK:
        verify(root)
        progress(.05)
        env=dict(os.environ,CUDA_VISIBLE_DEVICES="-1",HF_HUB_OFFLINE="1",
                 TRANSFORMERS_OFFLINE="1",OMP_NUM_THREADS=str(threads),
                 MKL_NUM_THREADS=str(threads),PYTHONIOENCODING="utf8")
        with tempfile.TemporaryDirectory(prefix="h3_gigaam_") as tmp:
            out=Path(tmp)/"result.json"
            cmd=[sys.executable,str(Path(__file__).resolve()),"--worker",str(root),str(Path(path).resolve()),str(out),language or "auto",str(threads)]
            try:
                p=subprocess.run(cmd,env=env,capture_output=True,encoding="utf8",errors="replace",
                                 timeout=600,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
            except subprocess.TimeoutExpired as e:
                raise RuntimeError("GigaAM CPU recognition exceeded 600 seconds") from e
            if p.returncode or not out.is_file():
                raise RuntimeError("GigaAM CPU worker failed: "+(p.stderr or p.stdout or "no result")[-1800:])
            result=json.loads(out.read_text(encoding="utf8"))
        progress(.85)
        return result

def _worker(root, audio, output, language, threads):
    import shutil
    root=Path(root)
    sys.path[:0]=[str(root/"_runtime_tok0221"),str(root/"_runtime_tf4571")]
    # Use the installed bundled FFmpeg, with a private PATH; no system edits.
    import imageio_ffmpeg
    with tempfile.TemporaryDirectory(prefix="h3_gigaam_bin_") as tmp:
        target=Path(tmp)/("ffmpeg.exe" if os.name=="nt" else "ffmpeg")
        source=Path(imageio_ffmpeg.get_ffmpeg_exe())
        try: os.link(source,target)
        except OSError: shutil.copy2(source,target)
        os.environ["PATH"]=tmp+os.pathsep+os.environ.get("PATH","")
        os.environ["HF_MODULES_CACHE"]=str(Path(tmp)/"hf_modules")
        import torch
        import transformers,tokenizers
        assert transformers.__version__=="4.57.1" and tokenizers.__version__=="0.22.1"
        from transformers import AutoModel
        torch.set_num_threads(int(threads))
        torch.set_num_interop_threads(1)
        started=time.perf_counter()
        m=AutoModel.from_pretrained(str(model_path(root)),trust_remote_code=True,
                                    local_files_only=True,device="cpu",fp16_encoder=False).eval()
        loaded=time.perf_counter()
        with torch.inference_mode():
            result=m.transcribe_longform(str(audio),word_timestamps=True,
                        language=None if language=="auto" else language,fr_batch_size=2,vad_batch_size=8)
        heads={}
        for name,value in result.items():
            rows=[];words=[]
            for seg in value.segments:
                ws=[{"word":w.text,"start":float(w.start),"end":float(w.end)} for w in seg.words or []]
                rows.append({"start":float(seg.start),"end":float(seg.end),"text":seg.text,"words":ws})
                words.extend(ws)
            heads[name]={"segments":rows,"words":words}
        Path(output).write_text(json.dumps({"heads":heads,"seconds":round(time.perf_counter()-loaded,3),
            "load_seconds":round(loaded-started,3)},ensure_ascii=False,allow_nan=False),encoding="utf8")

def install(root):
    """Explicit installation only; no dependencies replaced in the main environment."""
    import requests
    root=Path(root);model=model_path(root);model.mkdir(parents=True,exist_ok=True)
    for name,expected in HASHES.items():
        dest=model/name
        if dest.is_file():
            with dest.open("rb") as f:
                if hashlib.file_digest(f,"sha256").hexdigest()==expected:continue
        tmp=dest.with_suffix(dest.suffix+".part")
        print("Downloading",name,flush=True)
        try:
            with requests.get("https://huggingface.co/ai-sage/GigaAM-v4/resolve/"+REVISION+"/"+name,
                              stream=True,timeout=(20,90)) as response:
                response.raise_for_status()
                with tmp.open("wb") as f:
                    for block in response.iter_content(2**20):f.write(block)
            with tmp.open("rb") as f:
                if hashlib.file_digest(f,"sha256").hexdigest()!=expected:raise RuntimeError("Hash mismatch: "+name)
            tmp.replace(dest)
        finally:
            tmp.unlink(missing_ok=True)
    for folder,packages in [("_runtime_tf4571",["transformers==4.57.1","huggingface-hub==0.36.2"]),
                            ("_runtime_tok0221",["tokenizers==0.22.1"])]:
        subprocess.run([sys.executable,"-m","pip","install","--no-deps","--target",str(root/folder),*packages],check=True)
    verify(root)
    print("GigaAM-v4 installed; existing ComfyUI environment unchanged.",flush=True)

if __name__=="__main__":
    if len(sys.argv)==7 and sys.argv[1]=="--worker":_worker(*sys.argv[2:])
    elif sys.argv[1:]==["--install"]:install(home())
    else:raise SystemExit("Usage: python h3s_gigaam.py --install")
