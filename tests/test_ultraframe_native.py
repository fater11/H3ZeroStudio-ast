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

def test_ultra_mode_normalize_keys_and_validation(monkeypatch):
    mode,n="3+1",3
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
    changed=copy.deepcopy(p);changed["settings"]["ultraframe_mode"]="2+1"
    changed=C.normalize_project(changed)
    assert changed["settings"]["ultraframe_mode"]=="3+1"
    assert C.seg_steps(changed,0)==4
    assert C.segment_keys(changed)==before
    assert not U.active(dict(s,ultraframe_mode="2+1"))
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

def test_soundtrack_lock_preserves_video_mask_and_overrides_previous_audio():
    from comfy.nested_tensor import NestedTensor
    v=torch.randn(1,24,12,4,4)
    a=torch.full((1,32,2,65),-7.)
    vm=torch.ones(1,1,12,1,1);vm[:,:,:7]=0
    am=torch.ones(1,1,1,65);am[...,:37]=0
    z=dict(U.latent(v,a),noise_mask=NestedTensor((vm,am)))
    timeline=torch.arange(200,dtype=torch.float32).reshape(1,1,1,200).expand(1,32,2,200).clone()
    cov=torch.zeros(200);cov[40:80]=1
    out,locked=U.lock_soundtrack(z,timeline,17,cov)
    zv,za=out["samples"].unbind();vv,aa=out["noise_mask"].unbind()
    target,keep=locked
    assert torch.equal(zv,v) and torch.equal(vv,vm)
    assert torch.equal(za[...,keep],target[...,keep])
    assert torch.equal(za[...,~keep],a[...,~keep])
    assert not aa[...,keep].any()
    assert torch.equal(aa[...,~keep],am.expand_as(aa)[...,~keep])
    assert torch.equal(a,torch.full_like(a,-7.))
    sampled=U.latent(v,torch.randn_like(a))
    restored=U.restore_soundtrack(sampled,locked)["samples"].unbind()[1]
    assert torch.equal(restored[...,keep],target[...,keep])
    assert torch.equal(restored[...,~keep],sampled["samples"].unbind()[1][...,~keep])

def test_soundtrack_lock_full_and_empty():
    v=torch.zeros(1,24,12,4,4);a=torch.zeros(1,32,2,65)
    z=U.latent(v,a);track=torch.randn_like(a)
    out,locked=U.lock_soundtrack(z,track,0,torch.ones(65))
    assert torch.equal(out["samples"].unbind()[1],track)
    vm,am=out["noise_mask"].unbind()
    assert vm.all() and not am.any()
    assert U.lock_soundtrack(z,track,0,torch.zeros(65))==(z,None)
    assert U.lock_soundtrack(z,None,0)==(z,None)

def test_ultra_selected_upscaler_preserves_draft_and_invalidates_refine():
    p=project()
    q=copy.deepcopy(p)
    q['settings']['upscale_model']='minimax_h3_latent_upscaler_2d_conv_v1_bf16.safetensors'
    q=C.normalize_project(q)
    assert U.selected_upscaler(q['settings'])==q['settings']['upscale_model']
    assert C.segment_keys(p,kind='draft')==C.segment_keys(q,kind='draft')
    assert C.segment_keys(p,kind='refine')!=C.segment_keys(q,kind='refine')
    for name in ('steppe_h3.safetensors','minimax_h3_latent_upscaler_3d_conv_v2_temporal_bf16.safetensors'):
        with pytest.raises(ValueError,match='spatial'):
            U.selected_upscaler({'upscale_model':name})
