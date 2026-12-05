"""LD continuation and Hybrid contracts. CPU tensors and mocked sampler only."""
import json
import shutil
import subprocess
from pathlib import Path
import pytest
import torch
from h3s import h3s_core as C, h3s_ld_context as L, h3s_ld_hybrid as H
from fakes import FakeClip,FakeVAE,tiny_patcher

def project(**kw):
    s=dict(res_mode="custom",width=96,height=64,steps=2,cfg=1,
           sampler="euler",scheduler="simple",overlap_blocks=1,
           continuation_method="overlap",lock_overlap=False,continuity_ref=False,
           ld_context="native",ld_audio_frames=96,level_lock=False,latent_norm="off")
    s.update(kw)
    return C.normalize_project(dict(id="ld_test",settings=s,segments=[
        dict(id=str(i),frames=56,link=link,prompt="A person in the same room.")
        for i,link in enumerate(["cut","extend","extend","cut","extend"])]))

def av():
    v=torch.arange(C.latent_t(56),dtype=torch.float32).reshape(1,1,-1,1,1).expand(1,24,-1,2,2).clone()
    a=torch.arange(C.audio_len(56),dtype=torch.float32).reshape(1,1,1,-1).expand(1,32,2,-1).clone()
    return v,a

def test_ld_native_grid_and_shift():
    v,a=av();before=v.clone();target=torch.zeros_like(v)
    g=L.video_guides(v,target,22)
    assert [x["resolved_frame_index"] for x in g]==[0,1,5,9,13,17,18]
    assert torch.equal(torch.cat([x["latent"] for x in g],2),v[:,:,-7:])
    shifted=L.video_guides(v,target,22,1)
    assert [x["resolved_frame_index"] for x in shifted]==[-17,-16,-12,-8,-4,0,1,17,18]
    assert torch.equal(torch.cat([x["latent"] for x in shifted[:7]],2),v[:,:,-12:-5])
    assert torch.equal(torch.cat([x["latent"] for x in shifted[-2:]],2),v[:,:,-2:])
    assert torch.equal(v,before) and not target.any()
    with pytest.raises(ValueError): L.video_guides(v,target,22,3)
    with pytest.raises(ValueError): L.video_guides(v,target[:,:,:,:1,:],22)

@pytest.mark.parametrize("frames",[24,48,96,0])
def test_audio_end_alignment(frames):
    v,a=av()
    g=L.audio_guide(v,a,22,frames)
    if not frames:
        assert g is None
        return
    n=min(a.shape[-1],round(frames*40/24))
    assert g["audio_latent"].shape[-1]==n
    assert torch.equal(g["audio_latent"],a[...,-n:])
    assert round(g["resolved_frame_index"]*40/24+n)==round(22*40/24+a.shape[-1]-56*40/24)

def test_anchor_is_bounded_and_nonmutating():
    v,_=av();v=v/40
    ref=L.stats(v*.75-.04)
    out=L.anchored(v,ref,.5)
    assert torch.equal(v, av()[0]/40)
    assert (out.mean()-ref[0].mean()).abs()<(v.mean()-ref[0].mean()).abs()
    assert out.std()<v.std()
    assert torch.equal(L.anchored(v,None,0),v)
    with pytest.raises(ValueError):L.anchored(v,None,.5)

def test_guards():
    p=project();L.validate_project(p,C.plan(p))
    for changes in (dict(lock_overlap=True),dict(continuation_method="h3studio"),dict(final_mode="luna"),
                    dict(draft_from_final=True),dict(motion_masked_hold=True),dict(continuity_ref=True),
                    dict(latent_norm="texture"),dict(ld_context="shifted",ld_shift_blocks=3)):
        q=project(**changes)
        with pytest.raises(ValueError):L.validate_project(q,C.plan(q))
    assert L.refine_predecessor({"ld_refine_independent":True},object()) is None
    x=object();assert L.refine_predecessor({},x) is x

def test_sampling_target_is_fresh_and_conditioning_only(monkeypatch):
    from h3s import h3s_gen as G
    import comfy.model_management
    monkeypatch.setattr(comfy.model_management,"intermediate_device",lambda:torch.device("cpu"))
    p=project();items=C.plan(p);w,h=C.work_resolution(p["settings"],"full")
    v=torch.ones(1,24,items[0]["latent_t"],h//16,w//16)
    a=torch.ones(1,32,2,items[0]["audio_t"])
    prev={"v":v,"a":a,"last_frame":None}
    seen=[]
    def fake(m,noise,steps,cfg,sampler,scheduler,pos,neg,samples,denoise,callback,seed,**kw):
        iv,ia=samples.unbind()
        assert not iv.any() and not ia.any() and kw.get("noise_mask") is None
        kfs=pos[0][1]["minimax_keyframes"]
        assert len([k for k in kfs if "latent" in k])==7
        assert len([k for k in kfs if "audio_latent" in k])==1
        seen.append(True)
        return samples
    monkeypatch.setattr(G,"sample_pass",fake)
    G._sample_segment(tiny_patcher(),FakeClip(),FakeVAE(),p,1,items,prev,[])
    assert seen and v.all() and a.all()

def test_cache_keys_and_js(tmp_path):
    p=project(final_mode="refine",ld_refine_independent=True,ld_anchor_strength=.4)
    q=project(final_mode="refine",ld_refine_independent=False,ld_anchor_strength=.4)
    d=C.segment_keys(p,kind="draft")
    assert d==C.segment_keys(q,kind="draft")
    parts=[]
    r=C.segment_keys(p,kind="refine",parts=parts)
    assert r!=C.segment_keys(q,kind="refine")
    assert all(x.get("prev","")=="" for x in parts)
    dp=[]
    C.segment_keys(p,kind="draft",parts=dp)
    assert dp[1]["ld_anchor_ref_v1"]==d[0] and dp[4]["ld_anchor_ref_v1"]==d[3]
    assert "ld_anchor_ref_v1" not in dp[3]
    off=project(ld_context="off")
    n=project()
    assert [i for i,(a,b) in enumerate(zip(C.segment_keys(off,kind="full"),C.segment_keys(n,kind="full"))) if a!=b]==[1,2,4]
    node=shutil.which("node")
    if not node:pytest.skip("node unavailable")
    js=Path(__file__).resolve().parents[1]/"web/js/h3s_core.js"
    probe=tmp_path/"probe.mjs"
    probe.write_text(f'import {{normalizeProject,segmentSigs}} from {json.dumps(js.as_uri())};\nconst ps={json.dumps([p,q])}.map(normalizeProject);console.log(JSON.stringify(ps.map(p=>[segmentSigs(p,"draft"),segmentSigs(p,"refine")])));',encoding="utf-8")
    (da,ra),(db,rb)=json.loads(subprocess.check_output([node,str(probe)],encoding="utf-8"))
    assert da==db and ra!=rb

def test_hybrid_window_guard():
    assert H.window_spec(56,22,4,416,736)==([56]*4,158)
    for args in [(57,22,4,416,736),(56,56,4,416,736),(56,22,1,416,736),(56,22,4,417,736)]:
        with pytest.raises(ValueError):H.window_spec(*args)

def test_installed_ld_native_parity():
    # Real installed LD source, real Comfy packed-layout self-test; no sampling.
    engine,mc=H.installed_engine()
    v,a=av()
    from comfy.nested_tensor import NestedTensor
    src={"samples":NestedTensor((v,a))}
    target={"samples":NestedTensor((torch.zeros_like(v),torch.zeros_like(a)))}
    result,trim=mc(conditioning=[[torch.zeros(1,2,32),{}]],vae=None,latent=target,
                   context_length=22,audio_context_length=96,context_latent=src)
    assert trim==22
    actual=result[0][1]["minimax_keyframes"]
    expected=L.video_guides(v,target["samples"].unbind()[0],22)+[L.audio_guide(v,a,22,96)]
    assert len(actual)==len(expected)
    for x,y in zip(actual,expected):
        assert x["resolved_frame_index"]==pytest.approx(y["resolved_frame_index"])
        k="latent" if "latent" in y else "audio_latent"
        assert torch.equal(x[k],y[k])
    pl=engine.plan_windows([56]*4,22)
    assert pl["frames"]==158 and pl["latents"]==C.latent_t(158) and pl["audio"]==C.audio_len(158)
