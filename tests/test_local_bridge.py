from h3s import h3s_core as core
from h3s import h3s_region as region
import pytest


def test_rebase():
    w = dict(ws=1176, a=1176, b=1397, we=1436, frames=260)
    local = region.local_window(w, 1176)
    assert local == dict(ws=0, a=0, b=221, we=260, frames=260)
    assert w["a"] == 1176
    with pytest.raises(ValueError):
        region.local_window(w, 1177)


@pytest.mark.parametrize("gap", [0, 17])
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
    p["regions"] = [dict(id="r1", start=162 if gap else 129, end=192 if gap else 163, prompt="span", seed=2)]
    p["run"] = dict(region="r1", operation="full")
    norm = core.normalize_project(p)
    win = core.region_window(norm, norm["regions"][0], core.plan(norm))
    assert not win.get("error"), win
    img, audio, _, info = gen.run_project(pt, FakeClip(), vae, p, avae)
    assert info["full"]["partial"] and info["full"]["start_frame"] == 112
    assert img.shape[0] == image.shape[0]-112
    assert abs(audio["waveform"].shape[-1]-round(len(img)/24*audio["sample_rate"]))<=1
    take=info["regions"][0]
    assert take["a"]==win["a"] and take["b"]==win["b"]
    assert all(v["at"] in (win["a"],win["b"]) for v in take["seams"].values())
    assert len(info["segments"])==2
