import copy,json,shutil,subprocess
from pathlib import Path
import pytest
import torch
from h3s import h3s_core as C, h3s_ultraframe as U
from h3s import h3s_ultraframe_pilot as P,h3s_experimental as E

def project(mode="3+1"):
    return C.normalize_project({"id":"ultra_test","settings":{"final_mode":"refine","ultraframe_mode":mode,
        "res_mode":"mp","aspect":"9:16","megapixels":2.0,"model_preset":"pr",
        "continuation_method":"lf_protected","continuity_ref":False,"overlap_blocks":1},
        "model_presets":{"pr":{"id":"pr","name":"Pruned","base":"unet","model":next(iter(P.CANDIDATES)),
        "clip":"text.safetensors","vae":"video.safetensors","audio_vae":"audio.safetensors"}},
        "assets":[{"id":"ref","category":"other","file":"ref.png"}],
        "segments":[{"id":"a","frames":243,"link":"cut","refs":["ref"]},
                    {"id":"b","frames":260,"link":"extend","overlap_blocks":1,"refs":["ref"]}]})

@pytest.mark.parametrize("mode,n",[("2+1",2),("3+1",3)])
def test_ultra_mode_normalize_keys_and_validation(monkeypatch,mode,n):
    monkeypatch.setattr(E,"ready",lambda name:True)
    p=project(mode);s=p["settings"]
    assert U.active(s)
    assert C.resolution(s)==(1088,1920)
    assert C.work_resolution(s,"draft")==(544,960)
    assert C.seg_steps(p,0)==n+1
    assert C.pass_params(p,0,"draft")["steps"]==n
    assert C.pass_params(p,0,"refine")["steps"]==1
    assert C.pass_params(p,0,"refine")["seed"]==C.pass_params(p,0,"draft")["seed"]+1
    assert C.plan(p)[1]["overlap"]==22
    U.validate(p)
    before=C.segment_keys(p)
    changed=copy.deepcopy(p);changed["settings"]["ultraframe_mode"]="3+1" if mode=="2+1" else "2+1"
    changed=C.normalize_project(changed)
    assert all(a!=b for a,b in zip(before,C.segment_keys(changed)))
    ordinary=copy.deepcopy(p);ordinary["settings"]["ultraframe_mode"]=""
    assert all(a!=b for a,b in zip(before,C.segment_keys(ordinary)))
    bad=copy.deepcopy(p);bad["model_presets"]["pr"]["model"]="Turbo.safetensors"
    with pytest.raises(ValueError,match="compatible pruned"):U.validate(bad)
    bad=copy.deepcopy(p);bad["segments"][1]["overlap_blocks"]=2
    with pytest.raises(ValueError,match="22-frame"):U.validate(bad)
    with pytest.raises(ValueError,match="disconnect"):U.validate(p,object())

def test_legacy_splice_keeps_clean_av_prefix():
    # Test the actual pinned upstream splicer (no GPU/model loading).
    if not E.ready("UltraFrame"):pytest.skip("UltraFrame optional files absent")
    import importlib,sys,types
    root=E._source("UltraFrame");name="_h3lab_ultraframe_"+E.ULTRA_REV[:8]
    pkg=types.ModuleType(name);pkg.__path__=[str(root)];sys.modules.setdefault(name,pkg)
    mod=importlib.import_module(name+".extend_nodes")
    v=torch.randn(1,24,C.latent_t(243),4,4)
    a=torch.randn(1,32,2,C.audio_len(243))
    tv=torch.zeros(1,24,C.latent_t(260),4,4);ta=torch.zeros(1,32,2,C.audio_len(260))
    z,trim,ov=mod.splice_stage1_continuation(U.latent(tv,ta),U.latent(v,a),22,True)
    zv,za=z["samples"].unbind();mv,ma=z["noise_mask"].unbind()
    assert (trim,ov)==(0,22)
    assert torch.equal(zv[:,:,:7],v[:,:,-7:])
    assert not mv[:,:,:7].any() and mv[:,:,7:].all()
    k=int((ma==0).sum());assert k>0
    assert torch.equal(za[...,:k],a[...,-k:])

def test_steppe_direct_hidden(monkeypatch):
    monkeypatch.setattr(E,"ready",lambda name:True)
    assert E.options()==[E.STEPPENAME]

@pytest.mark.skipif(shutil.which("node") is None,reason="Node missing")
def test_ui_python_ultra_parity(tmp_path):
    p=project("3+1");script=tmp_path/"parity.mjs"
    js=Path(__file__).resolve().parents[1]/"web/js/h3s_core.js"
    script.write_text("import * as C from "+json.dumps(js.as_uri())+";\nconst p=C.normalizeProject("+json.dumps(p)+");\nconsole.log(JSON.stringify({s:p.settings,a:C.passParams(p,0,'draft'),b:C.passParams(p,0,'refine'),wh:C.resolution(p.settings)}));",encoding="utf8")
    res=subprocess.run(["node",str(script)],capture_output=True,text=True,encoding="utf8",timeout=20)
    assert res.returncode==0,res.stderr
    d=json.loads(res.stdout)
    assert d["s"]==p["settings"]
    assert d["a"]==C.pass_params(p,0,"draft") and d["b"]==C.pass_params(p,0,"refine")
    assert d["wh"]==[1088,1920]
