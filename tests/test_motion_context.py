"""Motion Context experiments: deterministic CPU contracts, not GPU quality claims."""
import torch
import pytest
from h3s import h3s_core as C, h3s_motion as M, h3s_seams as S, h3s_gen as G
from test_gen import project

def sample_project(**settings):
    p=C.normalize_project({"id":"motion_test","settings":settings,"segments":[
        {"id":"a","frames":124,"prompt":"A person walks.","link":"cut"},
        {"id":"b","frames":124,"prompt":"They continue walking.","link":"extend"},
        {"id":"c","frames":124,"prompt":"A new scene.","link":"cut"}]})
    return p

def test_geiru_keeps_timeline_and_only_extends_outgoing_overlap():
    p=sample_project()
    old=C.plan(p);keys=C.segment_keys(p)
    p["settings"]["motion_drop"]=True
    assert C.plan(p)==old
    assert [C.motion_tail(p,old,i) for i in range(3)]==[17,0,0]
    assert C.segment_keys(p)[0]!=keys[0]
    assert C.segment_keys(p)[1]!=keys[1]
    assert C.segment_keys(p)[2]==keys[2]
    item=M.extra_item(old[0],17)
    assert item["latent_t"]==old[0]["latent_t"]+5
    assert item["audio_t"]-old[0]["audio_t"] in (28,29)
    assert item["start"]==old[0]["start"]

def test_geiru_sample_wrapper_crops_both_latents(monkeypatch):
    p=sample_project(motion_drop=True)
    items=C.plan(p)
    calls=[]
    def sampler(m,c,vae,project,index,expanded,*args,**kwargs):
        it=expanded[index];calls.append(it["frames"])
        return torch.ones(1,24,it["latent_t"],4,4),torch.ones(1,32,2,it["audio_t"])
    monkeypatch.setattr(G,"_sample_segment",sampler)
    monkeypatch.setattr(M,"validate_tail_budget",lambda *a:None)
    v,a=G.sample_segment(None,None,None,p,0,items,None,[])
    assert calls==[141]
    assert v.shape[2]==items[0]["latent_t"] and a.shape[-1]==items[0]["audio_t"]
    G.sample_segment(None,None,None,p,1,items,None,[])
    assert calls==[141,124]
    G.sample_segment(None,None,None,p,0,items,None,[],kind="refine")
    assert calls[-1]==124

def test_masked_prefix_exact_and_released_frames_unchanged():
    original=torch.randn(1,24,7,2,2)
    result=torch.randn_like(original)
    w=G.video_lock_weights(7,4,1)
    new=M.exact_video_prefix(result,original,w)
    assert torch.equal(new[:,:,:3],original[:,:,:3])
    assert torch.equal(new[:,:,3:],result[:,:,3:])
    assert not torch.equal(result[:,:,:3],new[:,:,:3])

@pytest.mark.parametrize("cycles",[1,2])
def test_decode_context_is_before_overlap_and_preserves_frame_count(cycles):
    prior=torch.arange(37.).reshape(1,1,37,1,1)
    cur=torch.ones(1,1,37,1,1)*999
    expected=C.frames_for_latent(37)
    seen=[]
    def decode(v):
        seen.append(v.clone())
        return torch.zeros(C.frames_for_latent(v.shape[2]),4,4,3)
    fr=M.decode_context(decode,cur,prior,22,cycles)
    assert len(fr)==expected
    stop=prior.shape[2]-C.latent_t(22)
    assert torch.equal(seen[0][:,:,:cycles*5],prior[:,:,stop-cycles*5:stop])
    assert torch.equal(seen[0][:,:,cycles*5:],cur)

def test_motion_probe_static_and_overlap():
    before=torch.zeros(22,16,16,3)
    after=torch.zeros(34,16,16,3)
    after[22:]=.2
    r=S.motion_probe(before,after,22)
    assert r["static_fraction_after"]==1
    assert r["overlap_rgb_mae"]==0
    assert r["luma_step"]==pytest.approx(.2)

def test_chain_tiled_changes_only_refine_key_and_auto_tiles():
    p=sample_project(final_mode="refine")
    draft=C.segment_keys(p,kind="draft")
    refine=C.segment_keys(p,kind="refine")
    p["settings"]["chain_tiled"]=True
    assert C.segment_keys(p,kind="draft")==draft
    assert C.segment_keys(p,kind="refine")!=refine
    p["settings"]["motion_tile_vram"]=16
    assert C.motion_tiles(p["settings"])==(640,640,192,192)
    p["settings"]["motion_tile_vram"]=24
    assert C.motion_tiles(p["settings"])==(896,704,256,320)


def test_disk_decode_resumes_exact_frame_grid(tmp_path):
    from h3s import h3s_motion_disk as D
    v=torch.arange(37.).reshape(1,1,37,1,1)
    calls=[]
    def decoder(x):
        calls.append(x.shape[2])
        # Synthetic decoder outputs absolute-time pixel coordinates, starting
        # at the first latent's complete 17-frame cycle.
        n=C.frames_for_latent(x.shape[2])
        at=17*(int(x.flatten()[0])//5)
        return torch.arange(at,at+n).float().view(-1,1,1,1).expand(-1,2,2,3).clone()
    def stop(done,total):
        if done==1:raise RuntimeError("interrupted")
    with pytest.raises(RuntimeError,match="interrupted"):
        D.decode_disk(tmp_path,decoder,v,chunk_cycles=2,progress=stop)
    assert len(calls)==1
    out=D.decode_disk(tmp_path,decoder,v,chunk_cycles=2)
    assert len(calls)==len(list(D.chunk_ranges(37,2)))
    assert torch.equal(out[:,0,0,0],torch.arange(C.frames_for_latent(37)).float())
    out[0]=999
    again=D.decode_disk(tmp_path,decoder,v,chunk_cycles=2)
    assert again[0,0,0,0]==0
    assert len(calls)==len(list(D.chunk_ranges(37,2)))
    assert D.fingerprint(v)!=D.fingerprint(v+1)

def test_sparse_hold_is_explicit_optional_dependency(monkeypatch):
    import nodes
    obj=object()
    monkeypatch.delitem(nodes.NODE_CLASS_MAPPINGS,"MiniMaxH3SparseHold",raising=False)
    assert M.sparse_hold(obj,0,24) is obj
    with pytest.raises(RuntimeError,match="optional"):M.sparse_hold(obj,22,24)
    class Node:
        def apply(self,model,hold_frames,dense_after):
            assert model is obj and hold_frames==22 and dense_after==24
            return ("patched",)
    monkeypatch.setitem(nodes.NODE_CLASS_MAPPINGS,"MiniMaxH3SparseHold",Node)
    assert M.sparse_hold(obj,22,24)=="patched"

def test_audio_probe_known_alignment_and_silence():
    g=torch.Generator().manual_seed(7)
    a=torch.randn(1,24000,generator=g)
    b=a[:,-22000:].clone()
    r=S.audio_overlap_probe(a,b,24000,22)
    assert r["correlation"]==pytest.approx(1) and r["lag_ms"]==0 and r["level_db"]==0
    z=torch.zeros_like(a)
    assert S.audio_overlap_probe(z,z,24000,22)["correlation"] is None


def test_chain_tiled_contract_preserves_audio_and_mask(monkeypatch):
    import nodes
    import comfy.nested_tensor
    video=torch.randn(1,24,7,4,4)
    audio=torch.randn(1,32,2,40)
    vmask=torch.ones(1,1,7,4,4);vmask[:,:,:2]=0
    amask=torch.zeros(1,1,2,40)
    class Model:
        def get_callbacks(self,*args):return []
    class Tiled:
        @classmethod
        def sample(cls,m,pos,packet,sigmas,seed,*tiles):
            v,a=packet["samples"].unbind()
            vm,am=packet["noise_mask"].unbind()
            assert torch.equal(vm,vmask) and not am.any()
            assert torch.equal(a,audio)
            assert tiles==(640,640,192,192)
            class Result:
                result=({"samples":comfy.nested_tensor.NestedTensor((v+vm,a.clone()))},)
            return Result()
    monkeypatch.setitem(nodes.NODE_CLASS_MAPPINGS,"DenoMiniMaxH3TiledSampler",Tiled)
    out=M.tiled_refine(Model(),[],video,audio,vmask,amask,torch.tensor([.3,0.]),42,(640,640,192,192))
    v,a=out.unbind()
    assert torch.equal(v[:,:,:2],video[:,:,:2])
    assert torch.equal(a,audio)


def test_soft_pi_hold_native_weights():
    weights = G.video_lock_weights(12, 7, 2)
    assert M.soft_hold_weights(weights, 0) is weights
    soft = M.soft_hold_weights(weights, .15)
    assert torch.allclose(soft[:5], torch.full((5,), .85))
    assert torch.allclose(soft[5:7], weights[5:7] * .85)
    assert torch.equal(soft[7:], weights[7:])
    assert torch.equal(weights[:5], torch.ones(5))
    original = torch.ones(1,24,12,2,2)
    result = torch.zeros_like(original)
    assert torch.equal(M.exact_video_prefix(result, original, soft), result)
    with pytest.raises(ValueError):
        M.soft_hold_weights(weights, 1.1)
