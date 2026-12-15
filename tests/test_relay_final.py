import json
import shutil
import subprocess
from pathlib import Path
import pytest
from h3s import h3s_upscale_video as R
from h3s import h3s_library as L

JOB="1234567890abcdef1234567890abcdef"
REF={"type":"output","subfolder":"h3labstudio/p1","filename":"full_12345678.mp4"}

def test_graph_uses_relay_and_finalizer(monkeypatch):
    monkeypatch.setattr(R,"available",lambda engine="relay":{"ok":True,"model_name":R.MODEL_NAME,"vae_name":R.VAE_NAME})
    g=R.project_final_graph("source.mp4","p1",REF,JOB,chunk_frames=60,overlap_frames=15,output_resolution="2k")
    assert len(g)==5 and g["4"]["class_type"]==R.NODE
    assert g["4"]["inputs"]["chunk_frames"]==60
    assert g["5"]["class_type"]==R.FINAL_NODE
    assert g["5"]["inputs"]["video"]==["4",0]
    assert g["5"]["inputs"]["source_video"]==["1",0]
    assert json.loads(g["5"]["inputs"]["source_ref"])==REF
    assert g["4"]["inputs"]["filename_prefix"]==f"h3labstudio/p1/relay_work/{JOB}"
    assert g["4"]["inputs"]["stream_flash_decode"] is True

class Video:
    def __init__(self,path):self.path=str(path)
    def get_stream_source(self):return self.path

def test_source_and_finalizer_preserve_original_audio_and_frames(tmp_path,monkeypatch):
    import folder_paths
    import av
    import imageio_ffmpeg
    ff=shutil.which("ffmpeg") or imageio_ffmpeg.get_ffmpeg_exe()
    out=tmp_path/"output";root=out/"h3labstudio"/"p1";work=root/"relay_work";work.mkdir(parents=True)
    inp=tmp_path/"input";inp.mkdir()
    monkeypatch.setattr(folder_paths,"get_output_directory",lambda:str(out))
    monkeypatch.setattr(R,"_input_dir",lambda:str(inp))
    source=root/REF["filename"];staged=inp/f"h3_relay_final_{JOB}.mp4";raw=work/f"{JOB}_00001_.mp4"
    subprocess.run([ff,"-nostdin","-v","error","-y","-f","lavfi","-i","testsrc2=size=64x64:rate=24:duration=1",
        "-f","lavfi","-i","sine=frequency=440:sample_rate=48000:duration=1","-c:v","libx264","-c:a","aac","-shortest",str(source)],check=True)
    shutil.copyfile(source,staged)
    subprocess.run([ff,"-nostdin","-v","error","-y","-i",str(source),"-vf","scale=128:128","-an","-c:v","libx264",str(raw)],check=True)
    L.gallery_add(str(root),{"id":"full_12345678","kind":"final","pid":"p1","project":"Example","video":REF})
    assert R._project_final_source("p1",REF)[0]==source
    with pytest.raises(ValueError):R._project_final_source("p2",REF)
    # Reject a raw segment even if it is in the project directory.
    seg=root/"seg_12345678.mp4";shutil.copyfile(source,seg)
    with pytest.raises(ValueError,match="Assemble"):
        R._project_final_source("p1",{**REF,"filename":seg.name})
    # Reject wrong frame count rather than publish a truncated movie.
    bad=work/"bad.mp4"
    subprocess.run([ff,"-nostdin","-v","error","-y","-i",str(raw),"-frames:v","12","-c:v","libx264",str(bad)],check=True)
    with pytest.raises(RuntimeError,match="timeline mismatch"):
        R.finalize_project_video(Video(bad),Video(staged),"p1",json.dumps(REF),JOB)
    assert not (root/f"relay_{JOB}.mp4").exists()
    result=R.finalize_project_video(Video(raw),Video(staged),"p1",json.dumps(REF),JOB)
    final=root/result["filename"]
    assert R._video_meta(final)=={"frames":24,"fps":24,"wh":[128,128],"audio":True}
    def packets(path):
        with av.open(str(path)) as c:
            return [bytes(p) for p in c.demux(c.streams.audio[0]) if p.size]
    assert packets(source)==packets(final)
    assert source.is_file() and not raw.exists() and not staged.exists()
    rows=L.gallery_list("p1")
    assert any(e.get("relay") and e["video"]==result for e in rows)
    assert L.latest_final("p1")["video"]==REF

def test_final_queue_uses_project_source_and_native_prompt(monkeypatch,tmp_path):
    import urllib.request
    src=tmp_path/"src.mp4";src.write_bytes(b"video")
    inp=tmp_path/"input";inp.mkdir()
    monkeypatch.setattr(R,"_project_final_source",lambda pid,ref:(src,{}))
    monkeypatch.setattr(R,"_input_dir",lambda:str(inp))
    monkeypatch.setattr(R,"available",lambda engine="relay":{"ok":True,"model_name":R.MODEL_NAME,"vae_name":R.VAE_NAME})
    monkeypatch.setattr(R,"_nodes_present",lambda *ids:True)
    import io
    calls=[]
    def submit(req,timeout):
        calls.append(json.loads(req.data))
        return io.BytesIO(b'{"prompt_id":"queued-test","node_errors":{}}')
    monkeypatch.setattr(urllib.request,"urlopen",submit)
    q=R.queue_project_final("p1",REF,chunk_frames=60)
    assert q["prompt_id"]=="queued-test" and len(calls)==1
    assert calls[0]["prompt"]["5"]["class_type"]==R.FINAL_NODE
    assert (inp/calls[0]["prompt"]["1"]["inputs"]["file"]).read_bytes()==b"video"
