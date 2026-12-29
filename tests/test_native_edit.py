from h3s import h3s_core as core
import pytest
import torch
from h3s import h3s_native_edit as native
@pytest.mark.parametrize("gap", [0,17])
def test_local_span(tmp_path, monkeypatch, gap):
    import sys
    import folder_paths
    from pathlib import Path
    from h3s import h3s_gen as gen
    monkeypatch.syspath_prepend(str(Path(__file__).parent))
    from fakes import tiny_patcher, FakeClip, FakeVAE, FakeAudioVAE
    folder_paths.set_output_directory(str(tmp_path))
    p = dict(id="local_bridge", settings=dict(studio_colour=False, res_mode="custom", width=96, height=64,
             steps=2, cfg=1.0, sampler="euler", scheduler="simple", overlap_blocks=1),
             segments=[dict(id=str(i),link="cut",frames=56,prompt=str(i)) for i in range(4)])
    if gap:
        p["segments"][3]["gap"] = gap
    else:
        p["segments"][3]["link"] = "extend"
    pt, vae, avae = tiny_patcher(), FakeVAE(), FakeAudioVAE()
    image, _, _, _ = gen.run_project(pt, FakeClip(), vae, p, avae)
    p["regions"] = [dict(id="r1",native_edit=True,keep_audio=True, start=162 if gap else 129, end=192 if gap else 163, prompt="span", seed=2)]
    p["run"] = dict(region="r1", operation="full")
    norm = core.normalize_project(p)
    win = core.region_window(norm, norm["regions"][0], core.plan(norm))
    assert not win.get("error"), win
    img, audio, _, info = gen.run_project(pt, FakeClip(), vae, p, avae)
    if gap:
        assert not info["regions"][0].get("native_edit")
        return
    assert info["regions"][0].get("native_edit")
    assert len(img)==win["frames"]
    assert not info["segments"]
    saved=info["regions"][0]
    p["regions"][0].update(active_take="active",takes=[dict(id="active",key=saved["key"])])
    p["run"]=dict(operation="assemble", export_pipe=True,export_colour=False)
    _,audio_out,_,export=gen.run_project(pt,FakeClip(),vae,p,avae,return_latent=False,stream_output=True)
    assert export["full"]["frames"]==len(image)
    assert export["full"]["export_pipe_used"]
    assert audio_out["waveform"].shape[-1]>0
    assert info["regions"][0]["keep_audio"]
    assert info["regions"][0]["a"]==win["a"]


def test_anchor_slices(tmp_path):
    items=[dict(index=0,frames=56,start=0,end=56,overlap=0),dict(index=1,frames=56,start=102,end=158,overlap=0)]
    for i in [0,1]:
        torch.save(dict(v=torch.full((1,24,17,4,6),i+1.),a=torch.full((1,32,2,93),i+3.)),tmp_path/f"{i}.pt")
    win=dict(mode="bridge",ws=0,a=17,b=102,we=124,frames=124,head=17,tail=22,head_blocks=1,to_end=False,latent_t=37)
    v,a,_=native.source(items,win,lambda i:tmp_path/f"{i}.pt",(96,64))
    assert torch.all(v[:,:,:5]==1) and torch.all(v[:,:,-7:]==2)
    assert torch.all(a[...,:28]==3) and torch.all(a[...,-37:]==4)
    with pytest.raises(native.Incompatible):
        native.source(items,dict(win,b=103),lambda i:tmp_path/f"{i}.pt",(96,64))


def test_overlay():
    frames=torch.arange(10)
    out=native.overlay(frames,30,[(33,36,torch.full((3,),77))])
    assert out.tolist()==[0,1,2,77,77,77,6,7,8,9] and frames[3]==3


def test_pipe_region_pixels(tmp_path):
    from h3s import h3s_media as media, h3s_stream_export as pipe
    source=str(tmp_path/"source.mp4")
    dest=str(tmp_path/"result.mp4")
    media.write_mp4(source,torch.zeros(24,64,96,3),fps=24)
    plan=dict(project_dir=str(tmp_path),sources=[dict(path=source,frames=24,overlap=0,link="start",colour_key=None)],
              width=96,height=64,fps=24,frames=24,studio=False, edits=[(6,19,torch.ones(13,64,96,3))])
    audio=dict(waveform=torch.zeros(1,2,48000),sample_rate=48000)
    pipe.render(plan,dest,audio,encoder="cpu")
    result=media.read_frames(dest)
    assert len(result)==24 and media.video_info(dest)["has_audio"]
    assert result[:6].max()<.1 and result[6:19].min()>.9 and result[19:].max()<.1

from test_region import dirs, patcher, project, gen, region, FakeClip, FakeVAE, FakeAudioVAE

def test_native_two_stage(patcher, dirs, monkeypatch):
    out, inp = dirs
    calls = []
    real = region.sample_region

    def spy(*a, **k):
        calls.append((a[8], k.get("refine") is not None, tuple(a[6].shape[-2:])))
        v, sound = real(*a, **k)
        mv = region.masks(a[5], v.shape[2], sound.shape[-1], *v.shape[-2:])[0].bool()
        assert torch.equal(v[:,:,mv],a[6][:,:,mv].float())
        assert torch.equal(sound,a[7].float())
        return v,sound
    monkeypatch.setattr(region, "sample_region", spy)
    p = project(settings=dict(project()["settings"], studio_colour=False, width=192, height=128, final_mode="refine", refine_sigma=0.4),
                regions=[{"id": "r1", "native_edit":True, "keep_audio":True, "start": 20, "end": 40, "seed": 3}], run={"region": "r1"})
    # Region edits must never silently rebuild a missing base; seed the base take first.
    vae, avae = FakeVAE(), FakeAudioVAE()
    gen.run_project(patcher, FakeClip(), vae, dict(p, regions=[], run={}), avae)
    img, _, _, info = gen.run_project(patcher, FakeClip(), vae, p, avae)
    assert calls == [("draft", False, (4, 6)), ("refine", True, (8, 12))]
    assert info["regions"][0]["kind"] == "refine" and img.shape[1:] == (128, 192, 3)
    assert info["regions"][0]["native_edit"]
