"""DENO-compatible grain: deterministic seeds, bounded batch, source/alpha unchanged."""
import importlib.util
from pathlib import Path
import pytest
import torch
from h3s import h3s_grain as G

@pytest.fixture
def deno(monkeypatch):
    path=Path(G.__file__).resolve().parent.parent/"comfyui-deno-custom-nodes"/"deno_film_grain.py"
    if not path.is_file():pytest.skip("DENO not installed")
    spec=importlib.util.spec_from_file_location("deno_grain_reference",path)
    m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
    monkeypatch.setattr(G,"node",m.DenoFilmGrain)
    return m

@pytest.mark.parametrize("temporal",["fixed","changing"])
@pytest.mark.parametrize("size",[.25,1.,4.])
@pytest.mark.parametrize("tone",[True,False])
def test_pixel_arithmetic_matches_deno(deno,temporal,size,tone):
    frames=torch.rand((3,45,33,4),generator=torch.Generator().manual_seed(7))
    orig=frames.clone()
    cfg=G.normalize(dict(enabled=True,amount=6,grain_size=size,roughness=.25,tone_weighted=tone,temporal_mode=temporal,seed=91))
    expected=G._cpu_apply(frames,cfg,17,batch=1)
    actual=G._pixel_batch(frames,cfg,17,torch.device("cpu"))
    assert torch.equal(frames,orig)
    assert torch.equal(actual[...,3],orig[...,3])
    assert (actual-expected).abs().max().item()<2e-6
    sliced=torch.cat([G._pixel_batch(frames[:1],cfg,17,"cpu"),G._pixel_batch(frames[1:],cfg,18,"cpu")])
    assert torch.allclose(actual,sliced,atol=2e-6,rtol=0)

def test_cpu_batch4_resolution_and_off(deno):
    frames=torch.rand(4,64,96,3)
    cfg=G.normalize(dict(enabled=True,grain_scale_mode="resolution"))
    assert G.Processor(None).apply(frames) is frames
    # Pixel path must not run for resolution mode.
    expected=G._cpu_apply(frames,cfg,2,batch=1)
    actual=G.Processor(cfg,device="cpu").apply(frames,2)
    assert torch.equal(expected,actual)

def test_cuda_memory_reserve_uses_cpu(deno,monkeypatch):
    frames=torch.rand(2,32,32,3)
    cfg=G.normalize(dict(enabled=True))
    monkeypatch.setattr(torch.cuda,"mem_get_info",lambda *a:(0,0))
    processor=G.Processor(cfg,device="cuda:0")
    assert torch.equal(processor.apply(frames,7),G._cpu_apply(frames,cfg,7))
