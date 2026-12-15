"""Verify generation backend independence without loading another custom-node pack."""
import sys
from pathlib import Path
import torch
from h3s import h3s_upscale as U, h3s_accel as A, h3s_grain as G
from h3s.h3s_backends import registry

def test_local_runtime_no_external_registry(monkeypatch):
    import nodes
    import comfy.lora
    import comfy.utils
    old_hook=comfy.lora.model_lora_keys_unet
    old_flux=comfy.utils.flux_to_diffusers
    old_path=list(sys.path)
    # No external nodes available; any old ID deliberately points at a poison class.
    class Poison:
        def __init__(self,*a,**kw):
            raise AssertionError("external node invoked")
    monkeypatch.setattr(nodes,"NODE_CLASS_MAPPINGS",{k:Poison for k in (
        U.LEARNED_NODE,U.LEARNED_NODE_2D,U.PIXAROMA_NODE,"DenoFilmGrain",
        "DenoMiniMaxH3TiledSampler","Load LakonLab Adapter","pi-Flow Scheduler","DWD Decode")})
    local=registry.upscalers()
    assert set(local)=={U.LEARNED_NODE,U.LEARNED_NODE_2D,U.PIXAROMA_NODE}
    for key in local:
        assert U.node_class(key) is local[key]
        assert local[key].__module__.startswith("h3s.h3s_backends.")
    assert registry.tiled_sampler().__module__.startswith("h3s.h3s_backends.")
    assert type(G.node()).__module__.startswith("h3s.h3s_backends.")
    pack=A._import_veda()
    assert pack is not None
    assert all(m.__name__.startswith("h3s.h3s_backends.veda.") for m in pack)
    from h3s.h3s_backends.piflow import adapter,piflow_scheduler
    assert adapter.LakonLabAdapterLoader.__module__.startswith("h3s.h3s_backends.")
    assert adapter.DWDDecode.__module__.startswith("h3s.h3s_backends.")
    assert comfy.lora.model_lora_keys_unet is old_hook
    assert comfy.utils.flux_to_diffusers is old_flux
    assert sys.path==old_path
    class Sampling:
        def percent_to_sigma(self,x):return 1-x
    for steps in (2,4):
        sigmas=piflow_scheduler.get_piflow_schedule(Sampling(),steps,0.,.9035,.7)
        assert len(sigmas)==steps+1 and sigmas[-1]==0
        assert torch.all(sigmas[:-1]>sigmas[1:])
    x=torch.full((3,24,32,3),.5)
    cfg={"enabled":True,"seed":45}
    assert torch.equal(G.Processor(cfg,device="cpu").apply(x,7),
                       G.Processor(cfg,device="cpu").apply(x,7))
    assert not torch.equal(G.Processor(cfg,device="cpu").apply(x,7),x)
