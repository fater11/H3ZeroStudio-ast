"""Research bridge: default compatibility, guards, exact upstream CPU masks."""
from collections import OrderedDict
from types import SimpleNamespace
import copy
import pytest
import torch
from h3s import h3s_core as C, h3s_codecopsd as B

def fixture():
    return C.normalize_project({"id":"codec_test","settings":{"continuation_method":"lf_protected","memsave":{"mode":"off"},"accel":{"attention":"kitchen"}},
        "assets":[{"id":"v","category":"video","file":"ref.mp4"},{"id":"p","category":"character","file":"face.png"}],
        "segments":[{"id":"a","frames":124,"refs":["v","p"]},{"id":"b","frames":124,"refs":["p"],"link":"cut"}]})

def test_default_and_stage_keys():
    p=fixture()
    assert p["settings"]["codecopsd_enabled"] is False
    assert p["settings"]["codecopsd_drop"]==66
    q=copy.deepcopy(p);q["settings"]["codecopsd_enabled"]=True
    assert B.active(q["settings"],"full",[1])
    assert B.active(q["settings"],"draft",[1])
    assert not B.active(q["settings"],"refine",[1])
    assert not B.active(q["settings"],"full",[])
    for kind in ("full","draft"):
        a=C.segment_keys(p,kind=kind);b=C.segment_keys(q,kind=kind)
        assert a[0]!=b[0] and a[1]==b[1]
    q["settings"]["codecopsd_drop"]=50
    assert C.segment_keys(q,kind="full")[0]!=C.segment_keys(p,kind="full")[0]
    B.validate(q["settings"])

@pytest.mark.parametrize("key",["veda","spark","sparse","teacache","compile"])
def test_conflicting_acceleration_rejected(key):
    s=fixture()["settings"];s["accel"][key]=True
    with pytest.raises(ValueError,match=key):B.validate(s)

def test_special_modes_rejected():
    s=fixture()["settings"]
    for k in ("piflow_steps","segmented_refine","chain_tiled","motion_sparse_after"):
        with pytest.raises(ValueError,match=k):B.validate(dict(s,**{k:True}))
    with pytest.raises(ValueError,match="Kitchen"):B.validate(dict(s,accel={"attention":"pytorch"}))

def test_real_cpu_mask_and_cache():
    if not B.ROOT.is_dir():pytest.skip("official research backend not installed")
    g=B.backend("codecopsd_glue")
    if g.reader_problem():pytest.skip(g.reader_problem())
    frames=torch.rand((22,64,64,3),generator=torch.Generator().manual_seed(7))
    frames._h3zs_source_stamp=("synthetic",22,64,64)
    t=len(g.gazer.frame_groups(22,g.gazer.MINIMAX_H3))
    z=torch.zeros(1,24,t,4,4)
    cache=OrderedDict()
    mask=B.video_mask(frames,z,66,cache)
    assert mask.dtype==torch.bool and mask.numel()==t*4 and 0<int(mask.sum())<mask.numel()
    assert len(cache)==1
    assert torch.equal(mask,B.video_mask(frames,z,66,cache))
    with pytest.raises(ValueError,match="geometry"):B.video_mask(frames,z[:,:,:-1],66,cache)

def test_guard_existing_model_replacement():
    dm=type("MiniMaxH3Model",(),{})()
    dm.blocks=[object() for _ in range(50)]
    m=SimpleNamespace(model=SimpleNamespace(diffusion_model=dm),model_options={"transformer_options":{"patches_replace":{"dit":{}}}})
    with pytest.raises(ValueError,match="existing block replacements"):B.patch_model(m)

def test_official_layout_preserves_image_audio_and_generated_rows():
    if not B.ROOT.is_dir():pytest.skip("official research backend not installed")
    p=B.backend("patch")
    n=B.backend("nodes")
    assert callable(n.CodecOPSDLoRA.execute)
    refs=[{"kind":"image","latent_h":4,"latent_w":4},
          {"kind":"video","latent_t":3,"latent_h":4,"latent_w":4,"ref_audio_t":0},
          {"kind":"audio","ref_audio_t":3}]
    kfs=[{"resolved_frame_index":0,"latent":torch.zeros(1,24,1,4,4),
          "audio_latent":torch.zeros(1,32,2,2)}]
    keep=torch.tensor([True,False]*6)
    dense=p.mm.PackedLayout(5,3,4,4,8,keyframes=kfs,refs=refs)
    pruned=p.pruned_layout(5,3,4,4,8,kfs,refs,None,[None,keep])
    assert dense.seq_len-pruned.seq_len==6
    assert int(dense.img_update.sum())==int(pruned.img_update.sum())
    assert torch.equal(dense.audio_update,pruned.audio_update)
    assert torch.equal(pruned.cond_keep[:8],torch.ones(8,dtype=torch.bool))
    assert torch.equal(pruned.cond_keep[8:],keep)
    env=B.environment()
    assert env[0]==B.COMMIT and env[2]>2_000_000_000

def test_double_lora_guard():
    from h3s import h3s_models as M
    with pytest.raises(ValueError,match="ordinary LoRA list"):
        M.apply_loras(None,None,[{"on":True,"sm":1,"sc":0,"file":"turbo/"+B.FILENAME}])

def test_veda_combination_optin():
    s=fixture()["settings"]
    s["accel"]["veda"]=True
    s.update(codecopsd_enabled=True,codecopsd_veda_experiment=True,codecopsd_drop=50,final_mode="full")
    B.validate(s)
    for overrides in ({"codecopsd_drop":66},{"codecopsd_veda_experiment":False},{"final_mode":"refine"}):
        with pytest.raises(ValueError,match="veda"): B.validate(dict(s,**overrides))


def test_veda_accepts_pruned_layout_with_global_video_reference():
    from h3s import h3s_accel as A
    if not B.ROOT.is_dir():pytest.skip("CodecOPSD not installed")
    pack=A._import_veda()
    assert pack is not None
    h3=pack[0].h3_layout
    patch=B.backend("patch")
    refs=[{"kind":"image","latent_h":4,"latent_w":4},{"kind":"video","latent_t":3,"latent_h":4,"latent_w":4,"ref_audio_t":0}]
    keep=torch.tensor([True,False,False,True,False,True,True,False,True,False,False,True])
    lay=patch.pruned_layout(5,3,4,4,8,[],refs,None,[None,keep])
    spec=h3.describe(lay)
    assert spec.seq_len==lay.seq_len and spec.target.grid==(3,2,2)
    assert len(spec.references)==1 and len(spec.skipped)==1
    assert "no row-major grid" in spec.skipped[0]
