"""CPU contracts for the Studio 1.5 integration (no model or GPU required)."""
from fractions import Fraction
import pytest
import torch
from h3s import h3s_studio15 as ext, h3s_core as core, h3s_cache_validation as cv


def test_exact_samples_and_cumulative_concat():
    assert ext.exact_samples(39)==52000
    assert ext.exact_samples(39,32000)==65*800
    frames=[22,39,56,73]*15
    values=ext.concat_durations(frames,24)
    assert sum(Fraction(x) for x in values)==Fraction(round(Fraction(sum(frames)*1000000,24)),1000000)
    with pytest.raises(ValueError): ext.concat_durations([0],24)


def test_dialogue_boundary_and_repetition():
    plan={"beats":[{"frames":90,"overlap":0},{"frames":90,"overlap":39}]}
    prompts=["At 3.6s: <d>[Russian] Hello every one here</d>","At 1.7s: <d>[Russian] Hello every one here</d>"]
    issues=ext.continuity_issues(plan,prompts)
    assert {row[1] for row in issues}=={"dialogue_boundary","dialogue_repeat"}
    assert ext.continuity_issues(plan,prompts,song=True)==[]


def test_rerun_closure():
    items=[{"link":"start","overlap":0},{"link":"extend","overlap":39},{"link":"extend","overlap":39},{"link":"cut","overlap":0},{"link":"extend","overlap":39}]
    assert ext.rerun_dependencies(items,[1])==[1,2]
    assert ext.rerun_dependencies(items,[1,3])==[1,2,3,4]


def test_bridge_retry_rank():
    assert ext.bridge_rank({"head":{"ratio":3},"tail":{"ratio":1}})==(3,4)
    assert ext.bridge_should_retry({"head":{"ratio":3},"tail":{"ratio":1}})
    assert not ext.bridge_should_retry({"head":{"ratio":1}})
    assert not ext.bridge_should_retry({"head":{"ratio":1.1},"tail":{"ratio":1.5}})


def test_checkpoint_contract(tmp_path):
    p=tmp_path/"av.pt"
    data={"v":torch.zeros(1,24,12,2,3),"a":torch.zeros(1,32,2,65)}
    torch.save(data,p)
    assert cv.load_av_cache(p,require_audio=True,expected_video_extent=12,expected_audio_extent=65,expected_canvas=(48,32))["v"].shape==data["v"].shape
    with pytest.raises(cv.InvalidLatentCache): cv.load_av_cache(p,expected_audio_extent=64)
    with pytest.raises(cv.InvalidLatentCache): cv.load_av_cache(p,expected_canvas=(32,48))


def test_evidence_no_fabricated_pass():
    e=ext.evidence_graph({"speech":{"status":"matched"},"seam":{"status":"review","issues":["jump"]},"fingerprint":"abc"})
    assert e["status"]=="review" and e["fingerprint"]=="abc"
    assert next(x for x in e["checks"] if x["modality"]=="visual")["status"]=="unverified"


def test_tail_encode_exact_and_reject_bad_extent():
    class FakeVAE:
        def encode(self,pixels):
            assert pixels.shape[0]==39
            return torch.zeros(1,24,12,2,3)
    class Gen:
        @staticmethod
        def decode_video(vae,v):
            return torch.zeros(90,32,48,3)
        @staticmethod
        def decode_audio(vae,a,normalize=False):
            return {"waveform":torch.zeros(1,2,120000),"sample_rate":32000}
        @staticmethod
        def encode_audio(vae,audio):
            assert audio["waveform"].shape[-1]==52000
            return torch.zeros(1,32,2,65)
    prev={"v":torch.zeros(1,24,27,2,3),"a":torch.zeros(1,32,2,150)}
    v,a=ext.av_tail(Gen,FakeVAE(),object(),prev,39,90,"cpu")
    assert v.shape[2]==12 and a.shape[-1]==65
    with pytest.raises(ValueError): ext.av_tail(Gen,FakeVAE(),object(),prev,22,90,"cpu")


def test_native_av_tail_and_bridge_retry_normalize():
    normal=core.normalize_project({"settings":{"continuation_method":"lf_av_tail"},"segments":[{"frames":90},{"frames":90,"link":"extend","overlap_blocks":2}]})
    assert normal["settings"]["continuation_method"]=="lf_av_tail"
    assert normal["settings"]["context_carry"]=="latent"
    assert core.plan(normal)[1]["overlap"]==39
    r=core.normalize_region({"start":0,"end":10,"native_edit":True,"bridge_retry":True})
    assert r["bridge_retry"]
    assert not core.normalize_region({"start":0,"end":10,"bridge_retry":True})["bridge_retry"]


@pytest.mark.parametrize("final_mode",["full","refine"])
@pytest.mark.parametrize("method",["lf_av_tail","lf_audio_tail"])
def test_native_av_tail_runtime(tmp_path, monkeypatch, final_mode, method):
    import folder_paths
    from pathlib import Path
    from h3s import h3s_gen as gen
    monkeypatch.syspath_prepend(str(Path(__file__).parent))
    from fakes import tiny_patcher, FakeVAE, FakeAudioVAE, FakeClip
    folder_paths.set_output_directory(str(tmp_path))
    p = dict(id="av_tail_cpu", settings=dict(continuation_method=method, overlap_blocks=2,
             studio_colour=False, res_mode="custom", width=192 if final_mode=="refine" else 96, height=128 if final_mode=="refine" else 64, steps=1,
             cfg=1.0, sampler="euler", scheduler="simple", final_mode=final_mode, draft_scale=0.5, refine_steps=1, audio_seam_lock=True),
             segments=[dict(id="s1",frames=56,link="cut",prompt="one"),
                       dict(id="s2",frames=56,link="extend",overlap_blocks=2,prompt="two")])
    calls=[]
    real=ext.av_tail
    real_audio=ext.audio_tail
    def spy(*args,**kwargs):
        assert method=="lf_av_tail", "hybrid must not re-encode video"
        v,a=real(*args,**kwargs)
        calls.append((v.shape[2],a.shape[-1]))
        return v,a
    def audio_spy(*args,**kwargs):
        a=real_audio(*args,**kwargs)
        if method=="lf_audio_tail": calls.append((0,a.shape[-1]))
        return a
    monkeypatch.setattr(ext,"av_tail",spy)
    monkeypatch.setattr(ext,"audio_tail",audio_spy)
    images, audio, latent, info = gen.run_project(tiny_patcher(), FakeClip(), FakeVAE(), p, FakeAudioVAE())
    assert calls==([(12,65)] if method=="lf_av_tail" else [(0,65)])
    assert images.shape[0]==73
    assert audio["waveform"].shape[-1]==ext.exact_samples(73,audio["sample_rate"])


def test_seam_audit_real_decoded_av(tmp_path):
    from h3s import h3s_media as media
    sr=32000
    n=56
    wave=(torch.sin(torch.arange(ext.exact_samples(n,sr))*0.05)*0.1).repeat(2,1)
    a,b=tmp_path/"a.mp4",tmp_path/"b.mp4"
    media.write_mp4(str(a),torch.zeros(n,64,96,3),fps=24,waveform=wave,sample_rate=sr)
    media.write_mp4(str(b),torch.ones(n,64,96,3),fps=24,waveform=wave,sample_rate=sr)
    report=ext.seam_audit(b,a,39)
    assert report["status"]=="review"
    assert "Sharp visual jump" in report["issues"]
    assert report["overlap_frames"]==39 and report["audio_overlap"] is not None

def test_hybrid_normalization():
    p=core.normalize_project({"settings":{"continuation_method":"lf_audio_tail","lock_overlap":False,"context_carry":"both"},"segments":[{"id":"a","frames":90},{"id":"b","frames":90,"link":"extend","overlap_blocks":2}]})
    assert p["settings"]["continuation_method"]=="lf_audio_tail"
    assert p["settings"]["context_carry"]=="latent" and p["settings"]["lock_overlap"]
    assert core.plan(p)[1]["overlap"]==39


@pytest.mark.parametrize("kind",["full","draft","refine"])
def test_hybrid_cache_separation(kind):
    import copy
    base={"id":"cache_hybrid","settings":{"overlap_blocks":2,"seed":123},
          "segments":[{"id":"a","frames":90,"link":"cut"},{"id":"b","frames":90,"link":"extend","overlap_blocks":2}]}
    keys=[]
    for mode in ("lf_guide","lf_av_tail","lf_audio_tail"):
        p=copy.deepcopy(base)
        p["settings"]["continuation_method"]=mode
        keys.append(core.segment_keys(core.normalize_project(p),kind=kind))
    assert len({k[0] for k in keys})==1
    assert len({k[1] for k in keys})==3
