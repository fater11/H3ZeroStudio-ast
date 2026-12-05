import copy,importlib.util
from pathlib import Path
import pytest,torch
from h3s import h3s_geiru as E,h3s_native_continue as L,h3s_core as C,h3s_gen as G
from test_lf_pi import project
from test_gen import patcher
from fakes import FakeClip,FakeVAE

def test_anchor_noise_restores_original_av():
    v=torch.randn(1,24,17,4,4);a=torch.randn(1,32,2,94)
    w=torch.zeros(17);w[:7]=1;wa=torch.zeros(94);wa[:36]=1
    guard,vv,aa,ww,aw,_=L.prepare(v,a,v,a,w,wa,False,0)
    anchor=E.anchor_frame(v+1)
    original=v.clone()
    result,mask,n=E.prepare({"geiru_anchor":True,"geiru_noise":.8},vv,ww,guard,anchor)
    assert n==7 and torch.equal(result[:,:,:1],anchor)
    assert mask[0]==1 and mask[6]==1 and mask[1]<mask[5]<1
    assert torch.equal(v,original) and torch.equal(ww,w)
    ov,oa,_=L.restore(guard,result+2,aa+2)
    assert torch.equal(ov[:,:,:7],original[:,:,:7])
    assert torch.equal(oa[...,:36],a[...,:36])

def test_opt_in_and_cache():
    p=project(nondwd=True)
    s=p["settings"]
    assert not E.active(s)
    k=C.segment_keys(p)
    p["settings"].update(geiru_anchor=True,geiru_balance=20,geiru_noise=.8)
    q=C.normalize_project(p)
    E.validate_settings(q["settings"])
    qk=C.segment_keys(q)
    assert qk[0]==k[0] and qk[1]!=k[1]
    for v in (dict(pi_nondwd=False),dict(continuation_method="lf_pi_guide"),dict(final_mode="refine"),dict(geiru_late_step=4),dict(accel={"veda":True})):
        with pytest.raises(ValueError):E.validate_settings(dict(q["settings"],**v))

@pytest.mark.parametrize("pi",[False,True])
def test_actual_native_sampling_guard(pi,patcher,monkeypatch):
    p=project("lf_pi_protected" if pi else "lf_protected",True)
    p["settings"].update(geiru_anchor=True,geiru_noise=.8,geiru_balance=1,scene_palette_anchor=False)
    if not pi:p["settings"].update(piflow_steps=0)
    p=C.normalize_project(p);items=C.plan(p);n=C.latent_t(items[1]["overlap"])
    w,h=C.work_resolution(p["settings"],"full")
    v=torch.randn(1,24,items[0]["latent_t"],h//16,w//16);a=torch.randn(1,32,2,items[0]["audio_t"])
    prev={"v":v,"a":a,"last_frame":None,"geiru_anchor":E.anchor_frame(v)}
    monkeypatch.setattr(G,"piflow_patch_and_sigmas",lambda m,*args:(m,torch.tensor([1.,.75,.5,.25,0.])))
    out,au=G._sample_segment(patcher,FakeClip(),FakeVAE(),p,1,items,prev,[])
    assert torch.equal(out[:,:,:n],v[:,:,-n:])
    aov=a.shape[-1]-round((items[0]["frames"]-items[1]["overlap"])/24*40)
    assert torch.equal(au[...,:aov],a[...,-aov:])

def test_external_backend_exact_cpu():
    path=Path(__file__).resolve().parents[2]/"geiru_context_suite/h3zs_attention_backend.py"
    spec=importlib.util.spec_from_file_location("geiru_test_backend",path)
    m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
    q=torch.randn(2,3,7,8);k=torch.randn(2,3,11,8);v=torch.randn(2,3,11,12);scale=.3
    o,l=m.lse(q,k,v,scale)
    z=q@k.transpose(-1,-2)*scale
    assert torch.allclose(o,z.softmax(-1)@v,atol=1e-6)
    assert torch.allclose(l,z.logsumexp(-1),atol=1e-6)
    assert torch.allclose(m.attention(q,k,v,scale),o)

def test_hybrid_validation():
    s=project(nondwd=True)["settings"];s.update(piflow_steps=0,geiru_hybrid=True,geiru_window=124,geiru_window_overlap=39,geiru_switch_step=2)
    E.validate_settings(s)
    for v in (dict(geiru_window_overlap=124),dict(geiru_window=125),dict(geiru_switch_step=4)):
        with pytest.raises(ValueError):E.validate_settings(dict(s,**v))
