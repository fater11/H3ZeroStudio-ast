import json
from pathlib import Path
import pytest
import torch
from h3s import h3s_media as M, h3s_stream_export as P


def test_tail_trim_packet_copy_and_repair(tmp_path, monkeypatch):
    a=tmp_path/"a.mp4";b=tmp_path/"b.mp4"
    for path in (a,b):
        M.write_mp4(str(path),torch.rand(20,64,96,3),fps=24,pix_fmt="yuv420p",keyframes={0,4})
        Path(str(path)+".json").write_text(json.dumps({"shared420":1,"fps":24,"overlap":4}))
    plan={"project_dir":str(tmp_path),"width":96,"height":64,"fps":24,"frames":30,"studio":False}
    entries=[({"path":str(a),"frames":20,"overlap":4,"link":"extend"},16),
             ({"path":str(b),"frames":20,"overlap":4,"link":"extend"},14)]
    # Real compatible packet-copy for a trailing end marker.
    p,hit=P._export_clip(plan,*entries[0],"cpu")
    q,hit=P._export_clip(plan,*entries[1],"cpu")
    assert M.h264_signature(p)==M.h264_signature(q)==M.h264_signature(str(b))
    assert M.decoded_frame_count(q)==14
    # Deliberately contaminate the existing cache with a different SPS/PPS.
    other=tmp_path/"different.mp4"
    M.write_mp4(str(other),torch.zeros(14,64,96,3),fps=24,pix_fmt="yuv420p",preset="ultrafast")
    assert M.h264_signature(str(other))!=M.h264_signature(p)
    import shutil
    shutil.copyfile(other,q)
    before=Path(p).read_bytes()
    def no_encode(*args,**kw):
        pytest.fail("A valid source packet-copy should repair the outlier without encoding")
    monkeypatch.setattr(P,"_run_clip_encoder",no_encode)
    repaired=P._compatible_export_parts(plan,[p,q],entries,"cpu")
    assert repaired==[p,q] and Path(p).read_bytes()==before
    assert M.h264_signature(q)==M.h264_signature(p)
    assert M.decoded_frame_count(q)==14
    # Compare every decoded pixel to the delivered range of the original master.
    assert torch.equal(M.read_frames(q), M.read_frames(str(b))[4:18])
    # Repeat the contamination and exercise the complete production smart-render path.
    shutil.copyfile(other,q)
    plan["sources"]=[e for e,_ in entries]
    audio={"waveform":torch.zeros(1,2,60000),"sample_rate":48000}
    final=str(tmp_path/"full.mp4")
    P.smart_render(plan,final,audio,"cpu")
    assert M.video_info(final)["frames"]==30 and M.video_info(final)["has_audio"]
    assert M.decoded_frame_count(final)==30
    assert torch.equal(M.read_frames(final),torch.cat([M.read_frames(str(a))[4:20],M.read_frames(str(b))[4:18]]))


def test_mixed_signature_repair_only_outlier(monkeypatch):
    sig={"a":("h264","yuv420p",96,64,b"A"),"b":("h264","yuv420p",96,64,b"B"),
         "c":("h264","yuv420p",96,64,b"A"),"master":("h264","yuv420p",96,64,b"B"),
         "normalized":("h264","yuv420p",96,64,b"A")}
    calls=[]
    monkeypatch.setattr(M,"h264_signature",lambda p:sig[p])
    monkeypatch.setattr(P,"_copy_shared_clip",lambda *a:False)
    def export(plan,entry,count,encoder,*,force_encode=False):
        calls.append((entry["path"],count,force_encode))
        return "normalized",False
    monkeypatch.setattr(P,"_export_clip",export)
    paths=P._compatible_export_parts({},["a","b","c"],[({"path":"master"},2)]*3,"cpu")
    assert paths==["a","normalized","c"] and calls==[("master",2,True)]


def test_uniform_retry_reuses_normalized_cache(monkeypatch):
    sig={"a":("h264","yuv420p",96,64,b"A"),"b":("h264","yuv420p",96,64,b"B"),
         "c":("h264","yuv420p",96,64,b"A"),"x":("h264","yuv420p",96,64,b"X")}
    monkeypatch.setattr(M,"h264_signature",lambda p:sig[p])
    monkeypatch.setattr(P,"_copy_shared_clip",lambda *a:False)
    calls=[]
    def export(plan,entry,count,encoder,*,force_encode=False):
        assert force_encode
        calls.append(entry["path"])
        return "x",True
    monkeypatch.setattr(P,"_export_clip",export)
    result=P._compatible_export_parts({},["a","b","c"],[({"path":x},2) for x in ("a","b","c")],"cpu")
    assert result==["x"]*3 and calls==["b","a","b","c"]
