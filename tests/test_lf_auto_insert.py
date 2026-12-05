import copy
import pytest
import torch
from comfy.nested_tensor import NestedTensor
from h3s import h3s_core as C,h3s_lf_auto as A,h3s_lf_insert as I

def av(frames):
    return {"v":torch.rand(1,24,C.latent_t(frames),2,2),"a":torch.rand(1,32,2,C.audio_len(frames))}
def latent(x):
    return {"samples":NestedTensor((x["v"],x["a"]))}

@pytest.mark.parametrize("profile,pool",[("balanced",(5,22,39)),("safe",(22,39,56))])
@pytest.mark.parametrize("risk,position",[("LOW",0),("MEDIUM",1),("HIGH",2)])
def test_auto_risk(monkeypatch,profile,pool,risk,position):
    ratio,spike={"LOW":(.7,1.2),"MEDIUM":(1.,1.5),"HIGH":(1.4,2.4)}[risk]
    monkeypatch.setattr(A,"activity",lambda *_:dict(steps=20,tail_ratio=ratio,spike_ratio=spike))
    p=C.normalize_project({"id":"lfauto","settings":{"continuation_method":"lf_guide","res_mode":"custom","width":480,"height":832},"segments":[{"id":"a","frames":124},{"id":"b","frames":141,"link":"extend"},{"id":"c","frames":141,"link":"extend"}]})
    old=copy.deepcopy(p)
    q,r=A.resolve_next(p,1,av(124),profile,119)
    q=C.normalize_project(q)
    assert p==old and r["risk"]==risk and r["selected_frames"]==pool[position]
    assert C.plan(q)[1]["overlap"]==pool[position] and C.plan(q)[-1]["end"]==362
    assert C.segment_keys(q,kind="full")[0]==C.segment_keys(p,kind="full")[0]
    assert C.segment_keys(q,kind="full")[1]!=C.segment_keys(p,kind="full")[1]

@pytest.mark.parametrize("head",[0,22,39])
def test_insert_guard(head):
    p=I.plan_insert(5,head,22)
    assert p["added_frames"]%3==0 and (p["frames"]-5)%17==0
    l=av(124);r=av(124)
    left=latent(l) if head else None
    # Some Lab local audio grids have a 1-token mismatch: choose a compatible anchor.
    if head and C.audio_len(124)-C.audio_len(124-head)!=C.audio_len(head):
        with pytest.raises(ValueError,match="phase"):I.prepare(p,latent(r),left)
        return
    src=I.prepare(p,latent(r),left)
    v,a,vm,am=src
    vv,aa=I.restore(v+7,a+9,src)
    n=C.latent_t(22);an=C.audio_len(22)
    assert torch.equal(vv[:,:,-n:],r["v"][:,:,:n])
    assert torch.equal(aa[...,-an:],r["a"][...,:an])
    if head:
        n=C.latent_t(head);an=C.audio_len(head)
        assert torch.equal(vv[:,:,:n],l["v"][:,:,-n:])
        assert torch.equal(aa[...,:an],l["a"][...,-an:])
    assert torch.equal(vv[vm.expand_as(v)==1],(v+7)[vm.expand_as(v)==1])

def test_insert_actual_sampler(patcher,dirs):
    from fakes import FakeClip,FakeVAE
    from h3s import h3s_gen as G
    x=av(124);x["v"]=torch.rand(1,24,C.latent_t(124),4,6)
    pos=G.encode_cond(FakeClip(),FakeVAE(),"continuous dance",[],96,64)
    out,report=I.ZL_H3NativeInsert().run(patcher,pos,pos,latent(x),5.,22,22,True,17,2,1.)
    v,a=I.streams(out)
    assert torch.equal(v[:,:,-7:],x["v"][:,:,:7])
    assert torch.equal(a[...,-C.audio_len(22):],x["a"][...,:C.audio_len(22)])

from test_gen import patcher,dirs

def test_editor_auto_resolve_saved(tmp_path,monkeypatch):
    import json,folder_paths
    p=C.normalize_project({"id":"lfauto_editor","settings":{"continuation_method":"lf_guide","final_mode":"full","quality":"final","res_mode":"custom","width":96,"height":64},"segments":[{"id":"a","frames":124},{"id":"b","frames":141,"link":"extend","overlap_blocks":1},{"id":"c","frames":141,"link":"extend","overlap_blocks":1}]})
    key="1234567890abcdef"
    p["segments"][0]["result"]={"key":key,"seg_key":key,"kind":"full"}
    folder_paths.set_output_directory(str(tmp_path))
    td=tmp_path/"h3labstudio"/p["id"]/"takes"/key;td.mkdir(parents=True)
    data=av(124);data["v"]=torch.rand(1,24,C.latent_t(124),4,6)
    torch.save(data,td/"latent.pt")
    (td/"recipe.json").write_text(json.dumps({"key":key,"seg":0,"seg_id":"a","kind":"full","parts":{"wh":[96,64],"frames":124}}))
    monkeypatch.setattr(A,"activity",lambda *_:dict(steps=20,tail_ratio=1.0,spike_ratio=1.5))
    before=copy.deepcopy(p)
    for profile,count in (("balanced",22),("safe",39)):
        answer=A.resolve_saved(p,1,profile)
        assert answer["report"]["selected_frames"]==count
        assert p==before
        q=copy.deepcopy(p);q["segments"][1].update(answer["segment"])
        assert C.plan(q)[-1]["end"]==362 and C.plan(q)[1]["overlap"]==count
        assert C.segment_keys(q,kind="full")[0]==C.segment_keys(p,kind="full")[0]
    q=copy.deepcopy(p);q["segments"][1]["locked"]=True
    with pytest.raises(ValueError):A.resolve_saved(q,1,"safe")
    q=copy.deepcopy(p);q["settings"]["width"]=128
    with pytest.raises(ValueError):A.resolve_saved(q,1,"safe")
    q=copy.deepcopy(p);q["segments"][0]["result"]={"key":"../bad"}
    with pytest.raises(ValueError):A.resolve_saved(q,1,"safe")
