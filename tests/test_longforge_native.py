import copy
import pytest
import torch
from h3s import h3s_native_continue as L,h3s_core as C

@pytest.mark.parametrize("guided",[False,True])
@pytest.mark.parametrize("external",[False,True])
def test_prefix_guard(guided,external):
    v=torch.randn(1,24,17,2,2);a=torch.randn(1,32,2,94)
    wv=torch.zeros(17);wv[:7]=1
    wa=torch.zeros(94);wa[:36 if not external else 94]=1
    oldv=v.clone();olda=a.clone()
    guard,vv,aa,vm,am,keys=L.prepare(v,a,v,a,wv,wa,guided,0 if external else 36)
    assert torch.equal(v,oldv) and torch.equal(a,olda)
    assert len(keys)==int(guided)
    if guided:
        assert torch.count_nonzero(vv[:,:,:7])==0 and vm.sum()==0
        assert torch.equal(keys[0]["latent"],oldv[:,:,:7])
        if external:
            assert "audio_latent" not in keys[0] and torch.equal(am,wa)
        else:
            assert torch.count_nonzero(aa[...,:36])==0 and am.sum()==0
            assert torch.equal(keys[0]["audio_latent"],olda[...,:36])
    else:
        assert torch.equal(vm,wv) and torch.equal(am,wa)
    ov,oa,_=L.restore(guard,vv+1,aa+2)
    assert torch.equal(ov[:,:,:7],oldv[:,:,:7])
    assert torch.equal(ov[:,:,7:],vv[:,:,7:]+1)
    sel=wa==1
    assert torch.equal(oa[...,sel],olda[...,sel])
    assert torch.equal(oa[...,~sel],aa[...,~sel]+2)

def test_live_core_contract():
    L.require_native(False)
    L.require_native(True)

def test_mode_keys_and_continuity():
    p=C.normalize_project({"id":"lf","settings":{"continuation_method":"protected","context_carry":"latent"},"segments":[{"id":"a","frames":124},{"id":"b","frames":141,"link":"extend"}]})
    keys=C.segment_keys(p,kind="full")
    for mode in ("lf_protected","lf_guide"):
        q=copy.deepcopy(p);q["settings"]["continuation_method"]=mode
        q=C.normalize_project(q)
        assert q["settings"]["continuation_method"]==mode and q["settings"]["context_carry"]=="latent"
        assert C.continuity_picture(q,1)==0 and C.plan(p)==C.plan(q)
        k=C.segment_keys(q,kind="full")
        assert k[0]==keys[0] and k[1]!=keys[1]
    assert C.plan(p)[1]["overlap"]==22

# Exercise the actual H3 tiny-model path, not merely the tensor helpers.
from test_gen import patcher, dirs, project
from fakes import FakeClip, FakeVAE, FakeAudioVAE
from h3s import h3s_gen as G

@pytest.mark.parametrize("mode",["lf_protected","lf_guide"])
def test_real_sampler_native_mode(mode,patcher,dirs):
    p=project(id=mode)
    p["settings"].update(continuation_method=mode,context_carry="latent",lock_overlap=True,audio_context_sec=0,level_lock=False,anchor=0,latent_norm="off",motion_masked_hold=False)
    p["segments"][1]["link"]="extend"
    _,_,_,info=G.run_project(patcher,FakeClip(),FakeVAE(),p,FakeAudioVAE(),None)
    d=dirs[0]/"h3labstudio"/mode/"cache"
    one,two=[torch.load(d/f"seg_{k}.pt",weights_only=True,map_location="cpu") for k in info["keys"]]
    its=C.plan(C.normalize_project(p))
    n=C.latent_t(its[1]["overlap"])
    assert torch.equal(two["v"][:,:,:n],one["v"][:,:,-n:])
    aov=one["a"].shape[-1]-round((its[0]["frames"]-its[1]["overlap"])/24*40)
    assert torch.equal(two["a"][...,:aov],one["a"][...,-aov:])
