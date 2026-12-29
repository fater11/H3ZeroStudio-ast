import json
import torch
import pytest
from h3s import h3s_integrity as I, h3s_library as L, h3s_store as S, h3s_seams as Q
from h3s import h3s_core as C

def test_integrity_recovery_and_checksum(tmp_path, monkeypatch):
    monkeypatch.setattr(L,"_out",lambda:str(tmp_path))
    monkeypatch.setattr(L,"_in",lambda:str(tmp_path))
    d=tmp_path/"h3labstudio"/"p0"
    td=d/"takes"/"abc"
    td.mkdir(parents=True)
    data={"v":torch.zeros(1,2,3,4,4),"a":torch.zeros(1,2,2,5)}
    torch.save(data,td/"latent.pt")
    L._write_json(str(td/"recipe.json"),{"key":"abc"})
    L._write_json(str(tmp_path/"h3labstudio"/"_projects"/"p0.json"),{"project":{"id":"p0","segments":[{"id":"s","takes":[{"id":"t","key":"abc"}],"active_take":"t"}]},"meta":{"segments":99}})
    r=I.check("p0",True)
    assert r["ok"] and r["hashed"]==2 and len(r["recoverable"])==1
    r=I.recover("p0")
    assert r["restored"] and (d/"cache"/"seg_abc.pt").is_file()
    assert L.project_find("p0")["meta"]["segments"]==1
    assert (d/"integrity"/"sha256.json").is_file()
    # Hard links must not be modified in place; simulate replaced take.
    (td/"latent.pt").unlink()
    torch.save(dict(data,v=torch.ones_like(data["v"])),td/"latent.pt")
    r=I.check("p0",True)
    assert any(x["code"]=="sha256_changed" for x in r["issues"])
    with pytest.raises(ValueError): I.recover("p0")
    (d/"assets").mkdir()
    (d/"assets"/"voice.wav").write_bytes(b"asset")
    (d/"full_keep.mp4").write_bytes(b"final")
    S.clear(str(d))
    assert (d/"assets"/"voice.wav").exists() and (d/"full_keep.mp4").exists() and td.exists()

def test_quality_metrics():
    y=torch.arange(20).float()[:,None,None].expand(20,8,8).clone()
    y[8:13]=y[7]
    q=Q.video_quality(y,9)
    assert q["freeze_ms"]>=200
    sr=16000
    t=torch.arange(sr*2)/sr
    x=torch.sin(2*torch.pi*4000*t)*.1
    x[sr:]=torch.sin(2*torch.pi*100*t[sr:])*.1
    x[sr]=1
    q=Q.audio_quality(x,sr,sr)
    assert q["high_band_ratio"]<.1 and q["click_ratio"]>2
    assert q["low_band_ratio"] is None or q["low_band_ratio"]>1

def test_region_flag_default_and_key():
    p=C.normalize_project({"id":"p","segments":[{"frames":124}],"regions":[{"id":"r","start":17,"end":51}]})
    r=p["regions"][0]
    assert r["keep_audio"] is False
    w=C.region_window(p,r)
    key=C.region_key(p,r,w,["abc"])
    assert C.region_key(p,dict(r,keep_audio=True),w,["abc"])!=key
