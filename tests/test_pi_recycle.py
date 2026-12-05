import copy
import torch
import pytest
from h3s import h3s_core as C, h3s_pi_recycle as R


class Encoder:
    def __init__(self):self.calls=[]
    def encode(self,pixels):
        self.calls.append(pixels.clone())
        t=C.latent_t(len(pixels))
        return torch.full((1,24,t,pixels.shape[1]//16,pixels.shape[2]//16),float(pixels.mean()))


@pytest.mark.parametrize("ov",[5,22,39,56])
def test_aligned_rgb_tail_and_resume(tmp_path,ov):
    v=torch.randn(1,24,C.latent_t(124),2,3)
    v0=v.clone()
    pixels=torch.linspace(0,1,124).view(-1,1,1,1).expand(124,32,48,3)
    vae=Encoder()
    a=R.cached_tail(tmp_path,"key",vae,v,ov,frames=pixels)
    assert a.shape==(1,24,C.latent_t(ov),2,3)
    assert torch.equal(vae.calls[0],(pixels[-ov:]*255).round()/255)
    assert torch.equal(v,v0)
    b=R.cached_tail(tmp_path,"key",vae,v,ov,load_frames=lambda:pytest.fail("Unexpected master read"))
    assert torch.equal(a,b) and len(vae.calls)==1
    c=R.cached_tail(tmp_path,"new",vae,v,ov,load_frames=lambda:pixels)
    assert torch.equal(c,a)
    with pytest.raises(RuntimeError,match="master missing"):
        R.cached_tail(tmp_path,"missing",vae,v,ov)


def test_wrong_grid_and_canvas_fail():
    vae=Encoder();v=torch.zeros(1,24,37,2,3)
    with pytest.raises(ValueError,match="frame grid"):
        R.clean_tail(vae,torch.zeros(124,32,48,3),v,23)
    with pytest.raises(ValueError,match="canvas"):
        R.clean_tail(vae,torch.zeros(124,32,32,3),v,22)
    assert not vae.calls


def test_recycle_only_changes_pi_extend_keys():
    p=C.normalize_project({"id":"pi_recycle","settings":{"piflow_steps":4},"segments":[{"id":"a","frames":124},{"id":"b","frames":124,"link":"extend"},{"id":"c","frames":124,"link":"cut"}]})
    baseline=C.segment_keys(p)
    q=copy.deepcopy(p);q["settings"]["piflow_reencode_overlap"]=True
    keys=C.segment_keys(q)
    assert keys[0]==baseline[0] and keys[1]!=baseline[1] and keys[2]==baseline[2]
    assert R.active(q["settings"])
    q["settings"]["piflow_steps"]=0;p["settings"]["piflow_steps"]=0
    assert C.segment_keys(q)==C.segment_keys(p)
    assert not R.active(q["settings"])


@pytest.mark.parametrize("enabled",[False,True])
def test_sampler_receives_clean_video_and_same_audio_keyframes(enabled,monkeypatch):
    from h3s import h3s_gen as G
    from fakes import FakeClip,FakeVAE
    import comfy.model_management
    monkeypatch.setattr(comfy.model_management,"intermediate_device",lambda:torch.device("cpu"))
    p=C.normalize_project({"id":"pi_sample","settings":{"piflow_steps":4,"piflow_reencode_overlap":enabled,"res_mode":"custom","width":96,"height":64,"overlap_blocks":1},
                          "segments":[{"id":"a","frames":124,"prompt":"one"},{"id":"b","frames":124,"link":"extend","prompt":"two"}]})
    items=C.plan(p);w,h=C.work_resolution(p["settings"],"full")
    ov=items[1]["overlap"];t=C.latent_t(ov)
    v=torch.full((1,24,items[0]["latent_t"],h//16,w//16),8.)
    a=torch.arange(items[0]["audio_t"],dtype=torch.float32).view(1,1,1,-1).expand(1,32,2,-1).clone()
    clean=torch.full((1,24,t,h//16,w//16),.25)
    prev={"v":v,"a":a,"pi_rgb_tail":clean,"last_frame":None}
    class ReachedConditioning(Exception):pass
    def inspect(cond,kfs):
        vk=next(k for k in kfs if k.get("latent") is not None)
        assert torch.equal(vk["latent"],clean if enabled else v[:,:,-t:])
        ak=next(k for k in kfs if k.get("audio_latent") is not None)
        expected_a=items[0]["audio_t"]-round((124-ov)/C.FPS*C.AUDIO_LATENT_FPS)
        assert torch.equal(ak["audio_latent"][...,-expected_a:],a[...,-expected_a:])
        raise ReachedConditioning
    monkeypatch.setattr(G,"encode_cond",lambda *a,**kw:[])
    monkeypatch.setattr(G,"add_keyframes",inspect)
    with pytest.raises(ReachedConditioning):
        G._sample_segment(None,FakeClip(),FakeVAE(),p,1,items,prev,[])
    assert torch.all(v==8.)
    assert torch.all(clean==.25)


def test_five_frame_anchor_is_explicit_and_preserves_old_grid():
    p=C.normalize_project({"id":"five_frame","settings":{"piflow_steps":4,"piflow_reencode_overlap":True,
        "continuation_method":"overlap","lock_overlap":True,"context_carry":"latent"},
        "segments":[{"id":"a","frames":294},{"id":"b","frames":294,"link":"extend"},
                    {"id":"c","frames":294,"link":"extend"},{"id":"d","frames":294,"link":"extend"}]})
    before=C.plan(p)
    q=copy.deepcopy(p)
    q["segments"][3].update(overlap_blocks=C.FIVE_FRAME_ANCHOR,frames=277)
    q=C.normalize_project(q)
    after=C.plan(q)
    assert q["segments"][3]["overlap_blocks"] == -3
    assert before[:3]==after[:3]
    assert after[3]["overlap"]==5 and C.latent_t(after[3]["overlap"])==2
    assert after[3]["end"]==before[3]["end"]
    assert after[3]["start"]==before[3]["start"]+17
    assert C.segment_keys(p)[:3]==C.segment_keys(q)[:3]
    for v in (0,-2):
        q["segments"][3]["overlap_blocks"]=v
        assert C.plan(q)[3]["overlap"]==0
