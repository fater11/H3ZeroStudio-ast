import copy
import torch
from h3s import h3s_palette_anchor as P,h3s_core as C

def test_frozen_palette_and_resume(tmp_path):
    g=torch.Generator().manual_seed(7)
    opener=torch.rand((12,32,32,3),generator=g)*.4+.2
    ref=P.capture(opener)
    old={k:v.clone() for k,v in ref.items()}
    path=P.cache_path(tmp_path,"draft","scene01")
    P.save(path,ref)
    restored=P.load(path)
    assert all(torch.equal(old[k],restored[k]) for k in old)
    assert path!=P.cache_path(tmp_path,"refine","scene01")
    for shift in (.04,.08,.12):
        current=opener+shift
        corrected=P.correct(current,restored,.5)
        assert torch.allclose(P.capture(corrected)["mean"],old["mean"]+shift*.5,atol=1e-5)
        assert all(torch.equal(old[k],restored[k]) for k in old)
        assert P.correct(current,restored,0) is current
    assert P.scene_start([{"link":"cut"},{"link":"extend"},{"link":"cut"},{"link":"extend"}],3)==2
    assert P.scene_start([{"link":"cut"},{"link":"extend"}],1)==0

def test_palette_keys_change_only_segmented():
    p=C.normalize_project({"id":"palette","settings":{"final_mode":"refine","segmented_refine":True,"segmented_draft_mp":.25},"segments":[{"id":"a","frames":124},{"id":"b","frames":141,"link":"extend"}]})
    assert p["settings"]["segmented_palette_anchor"] is True
    assert p["settings"]["segmented_palette_strength"]==.5
    q=copy.deepcopy(p);q["settings"]["segmented_palette_strength"]=.8
    for kind in ("draft","refine"):
        assert C.segment_keys(p,kind=kind)!=C.segment_keys(q,kind=kind)
    assert C.segment_keys(p,kind="full")==C.segment_keys(q,kind="full")
    p["settings"]["segmented_refine"]=q["settings"]["segmented_refine"]=False
    for kind in ("full","draft","refine"):
        assert C.segment_keys(p,kind=kind)==C.segment_keys(q,kind=kind)


def test_ordinary_palette_enabled_default_and_independent_keys():
    p=C.normalize_project({"id":"palette_default","settings":{"continuation_method":"lf_guide","final_mode":"refine"},"segments":[{"id":"a","frames":124},{"id":"b","frames":141,"link":"extend"}]})
    assert p["settings"]["scene_palette_anchor"] is True
    assert C.scene_palette_strength(p["settings"])==.5
    q=copy.deepcopy(p);q["settings"]["scene_palette_strength"]=.8
    for kind in ("full","draft","refine"):
        assert C.segment_keys(p,kind=kind)!=C.segment_keys(q,kind=kind)
    p["settings"]["scene_palette_anchor"]=q["settings"]["scene_palette_anchor"]=False
    for kind in ("full","draft","refine"):
        assert C.segment_keys(p,kind=kind)==C.segment_keys(q,kind=kind)
    assert C.scene_palette_strength(dict(p["settings"],scene_palette_anchor=True,piflow_steps=4))==0
    assert C.scene_palette_strength(dict(p["settings"],scene_palette_anchor=True,continuation_method="h3studio"))==0
    assert C.scene_palette_strength(dict(p["settings"],scene_palette_anchor=True,segmented_refine=True))==0

def test_full_palette_reference_and_no_latent_mutation(tmp_path):
    p=P.cache_path(tmp_path,"full","opener")
    frames=torch.rand(12,32,32,3)*.4+.2
    P.save(p,P.capture(frames))
    orig=frames.clone()
    corrected=P.correct(frames*.6,P.load(p),.5)
    assert torch.equal(frames,orig)
    assert torch.mean(corrected)>torch.mean(frames*.6)
    assert P.cache_path(tmp_path,"refine","opener")!=p
