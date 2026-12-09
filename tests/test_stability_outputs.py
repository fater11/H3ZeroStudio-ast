import json
from pathlib import Path
import pytest
import torch
from h3s import h3s_external_output as E, h3s_take_delete as D, h3s_library as L

def graph(port=0):
    return {"8":{"inputs":{"video":["7",port]}}}

def test_graph_ports():
    assert E.connected_outputs(graph(),7)=={0}
    assert E.connected_outputs(graph(1),"7")=={1}
    assert E.connected_outputs({"8":{"inputs":{"value":["7","0"]}}},"7")==set()

def test_generation_assembles_from_cache_without_mutating_project(monkeypatch):
    calls=[]
    def execute(p):
        p=json.loads(p) if isinstance(p,str) else p
        calls.append(p["run"].copy())
        if len(calls)==1:return torch.zeros(1,2,2,3),{},None,{"operation":"generate","segments":[{}]}
        return torch.zeros(1,2,2,3),{"waveform":"full"},None,{"operation":"assemble","full":{"video":{"filename":"x.mp4"},"frames":7}}
    p={"run":{"operation":"generate","only":2,"upto":2}}
    monkeypatch.setattr(E,"decode_final",lambda ref,n:torch.zeros(n,2,2,3))
    frames,audio,_,info=E.run(execute,p,graph(),7)
    assert frames.shape[0]==7 and audio["waveform"]=="full"
    assert len(calls)==2 and calls[1]["operation"]=="assemble" and calls[1]["only"]==-1 and calls[1]["upto"]==2
    assert p["run"]["operation"]=="generate" and p["run"]["only"]==2

def test_internal_generation_unchanged():
    p={"run":{"operation":"generate"}}
    def execute(value):
        assert value is p
        return "preview","audio",None,{"operation":"generate"}
    assert E.run(execute,p,{},7)[0]=="preview"

def test_audio_only_no_rgb_decode(monkeypatch):
    result=(torch.zeros(1,2,2,3),{"waveform":"full"},None,{"full":{"video":{"filename":"x"},"frames":7}})
    monkeypatch.setattr(E,"decode_final",lambda *a:pytest.fail("unnecessary RGB decode"))
    assert E.run(lambda p:result,{},graph(1),7)==result

def test_never_return_incomplete_external():
    with pytest.raises(RuntimeError,match="assembly did not"):
        E.run(lambda p:(torch.zeros(1,2,2,3),{},None,{"operation":"generate"}),{},graph(),7)

def test_real_mp4_decode(tmp_path,monkeypatch):
    import av,numpy as np,folder_paths
    monkeypatch.setattr(folder_paths,"get_output_directory",lambda:str(tmp_path))
    from h3s import h3s_disk_chain
    monkeypatch.setattr(h3s_disk_chain,"require_frame_ram",lambda *a:None)
    import comfy.model_management as mm
    monkeypatch.setattr(mm,"throw_exception_if_processing_interrupted",lambda:None)
    p=tmp_path/"test.mp4"
    with av.open(str(p),"w") as c:
        s=c.add_stream("libx264",rate=24);s.width=s.height=32;s.pix_fmt="yuv420p"
        for i in range(7):
            frame=av.VideoFrame.from_ndarray(np.full((32,32,3),20+i*20,dtype=np.uint8),format="rgb24")
            for packet in s.encode(frame):c.mux(packet)
        for packet in s.encode():c.mux(packet)
    ref={"type":"output","filename":p.name,"subfolder":""}
    result=E.decode_final(ref,7)
    assert result.shape==(7,32,32,3) and result.dtype==torch.float32 and result[-1].mean()>result[0].mean()
    with pytest.raises(RuntimeError,match="more frames"):E.decode_final(ref,1)
    def deny(*a):raise RuntimeError("no RAM")
    monkeypatch.setattr(h3s_disk_chain,"require_frame_ram",deny)
    with pytest.raises(RuntimeError,match="Gallery"):E.decode_final(ref,7)

KEY="1234567890abcdef"
OTHER="abcdef1234567890"
@pytest.fixture
def take(tmp_path,monkeypatch):
    monkeypatch.setattr(L,"_out",lambda:str(tmp_path))
    p={"id":"project","segments":[{"id":"s1","active_take":"other","takes":[{"id":"dead","key":KEY},{"id":"other","key":OTHER}],"result":{"key":OTHER}}]}
    d=Path(L.project_root("project"));td=d/"takes"/KEY;td.mkdir(parents=True)
    (td/"latent.pt").write_bytes(b"latent")
    (td/"recipe.json").write_text("{}")
    (d/("seg_"+KEY+".mp4")).write_bytes(b"video")
    (d/"cache").mkdir();(d/"cache"/("seg_"+KEY+".pt")).write_bytes(b"cache")
    L.project_save(p)
    return p,d,td

def test_physical_delete_inactive(take):
    p,d,td=take
    r=D.remove(p,"s1","dead")
    assert r["removed"]==4 and not td.exists() and not (d/("seg_"+KEY+".mp4")).exists()
    assert p["segments"][0]["takes"][0]["id"]=="dead" # caller owns UI transaction

def test_protect_dependency(take):
    p,d,td=take
    next_=d/"takes"/OTHER;next_.mkdir();(next_/"recipe.json").write_text(json.dumps({"parts":{"prev":KEY}}))
    with pytest.raises(ValueError,match="depends"):D.remove(p,"s1","dead")
    assert td.exists()

def test_protect_active_and_unknown(take):
    p,d,td=take
    p["segments"][0]["active_take"]="dead"
    with pytest.raises(ValueError,match="active"):D.remove(p,"s1","dead")
    p["segments"][0]["active_take"]="other"
    (td/"unknown.bin").write_bytes(b"keep")
    with pytest.raises(ValueError,match="Unknown"):D.remove(p,"s1","dead")
    assert td.exists()

def test_protect_shared_saved_project(take):
    p,d,td=take
    L.project_save({"id":"copy","segments":[{"result":{"key":KEY}}]})
    with pytest.raises(ValueError,match="saved project"):D.remove(p,"s1","dead")
    assert td.exists()
