"""DENO integration: no real GPU sampling."""
import torch
import pytest
from h3s import h3s_core as C, h3s_grain as G, h3s_series as S
from h3s import h3s_gen as gen
from test_gen import project
from fakes import tiny_patcher

def test_refine_modes_cache_separation():
    p=project(id="deno-mode-cache")
    p["settings"].update(final_mode="luna",steps=8)
    p=C.normalize_project(p)
    base=C.segment_keys(p)
    p["settings"]["tile_width"]=512
    assert C.segment_keys(C.normalize_project(p))==base
    p["settings"]["high_mode"]="clean"
    clean=C.segment_keys(C.normalize_project(p))
    assert clean!=base
    p["settings"]["tile_width"]=768
    assert C.segment_keys(C.normalize_project(p))==clean
    p["settings"]["high_mode"]="tiled"
    tiled=C.segment_keys(C.normalize_project(p))
    assert tiled!=clean
    p["settings"]["tile_width"]=896
    assert C.segment_keys(C.normalize_project(p))!=tiled

@pytest.mark.parametrize("mode",["clean","tiled"])
def test_completed_low_audio_survives_high_pass(mode,monkeypatch):
    import comfy.nested_tensor
    import comfy.sample
    import nodes
    from h3s.h3s_luna import luna_two_pass as L
    model=tiny_patcher()
    video=torch.randn(1,24,7,6,8)
    audio=torch.randn(1,32,2,40)
    expected=audio+2
    maskv=torch.ones_like(video);maskv[:,:,:1]=0
    maska=torch.ones_like(audio);maska[...,:3]=0
    expected=torch.where(maska==0,audio,expected)
    packed=lambda xs:comfy.nested_tensor.NestedTensor(xs)
    monkeypatch.setattr(comfy.sample,"fix_empty_latent_channels",lambda m,x,*a:x)
    monkeypatch.setattr(comfy.sample,"prepare_noise",lambda x,*a:x)
    calls=[]
    def sample(m,n,image,mask,nested,pos,neg,cfg,sampler,sigmas,seed,on_x0=None,on_step=None):
        calls.append(sigmas.tolist())
        v,a=image.unbind()
        if on_x0 is not None:
            out=packed((v+1,a+2));on_x0(out);return out
        assert torch.equal(a,expected)
        assert not mask[1].any()
        return packed((v+3,a+999))
    monkeypatch.setattr(L,"_sample",sample)
    class Tiled:
        @classmethod
        def sample(cls,m,pos,latent,sigmas,seed,*tiles):
            v,a=latent["samples"].unbind()
            assert torch.equal(a,expected)
            assert not latent["noise_mask"].unbind()[1].any()
            assert tiles==(896,704,256,320)
            calls.append(sigmas.tolist())
            class Result:
                result=({"samples":packed((v+3,a.clone()))},)
            return Result()
    monkeypatch.setitem(nodes.NODE_CLASS_MAPPINGS,"DenoMiniMaxH3TiledSampler",Tiled)
    out,_=L.two_pass_sample(model,[],[],None,{"samples":packed((video,audio)),"noise_mask":packed((maskv,maska))},
        None,None,"simple",2,1,123,1.,1.,.6,0,0,0,
        sigmas_low=torch.tensor([1.,0.]),sigmas_high=torch.tensor([.3,0.]),
        lift=lambda v,vae,hw,*a,**kw:torch.nn.functional.interpolate(v,size=(v.shape[2],*hw),mode="trilinear",align_corners=False),
        high_mode=mode,tile_config=(896,704,256,320))
    v,a=out["samples"].unbind()
    assert torch.equal(a,expected)
    assert torch.equal(v[:,:,:1],video[:,:,:1])
    assert len(calls)==2 and all(x[-1]==0 for x in calls)

def test_grain_chunks_match_absolute_frame_seed(monkeypatch):
    class Fake:
        def apply(self,frames,**kw):
            return (torch.stack([f+((kw["seed"]+kw["frame_offset"]+i)%10)*.001 for i,f in enumerate(frames)]),)
    monkeypatch.setattr(G,"node",lambda:Fake())
    frames=torch.ones(9,8,8,3)*.5
    cfg={"enabled":True,"seed":45}
    assert torch.equal(G.apply_all(frames,cfg,chunk=2),G.apply_all(frames,cfg,chunk=7))
    assert torch.all(frames==.5)
    assert G.apply_all(frames,{}) is frames
    assert G.tag(cfg)!=G.tag({**cfg,"amount":7})
    assert not G.tag({"enabled":False})

def test_music_energy_and_evidence():
    p=S.plan_song("Singer dances",8,lyrics="[Verse]\\n[0:01] Hello world",
       beats=1,word_timestamps=[{"word":"Hello","start":1,"end":2}],
       rhythm={"bpm":120,"beats":[1,2],"energy":{"window_seconds":1,"relative_db":[-6]*8}})
    m=S.music_beat_context(p,0)
    assert m["relative_energy_db"]==-6
    assert m["vocal_evidence"]["detected_seconds"]==1
    assert m["vocal_evidence"]["evidence"]=="detected_intervals"
    p=S.plan_song("Singer walks",8,beats=1)
    assert S.music_beat_context(p,0)["vocal_evidence"]["evidence"]=="unknown"


def test_real_deno_grain_chunk_stability_and_stream(tmp_path,monkeypatch):
    import importlib.util
    from pathlib import Path
    from h3s import h3s_media as media
    from h3s import h3s_stream_export as pipe
    source=Path(__file__).resolve().parents[2]/"comfyui-deno-custom-nodes"/"deno_film_grain.py"
    if not source.is_file():pytest.skip("Optional DENO nodes are not installed")
    spec=importlib.util.spec_from_file_location("_h3_test_deno_grain",source)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    monkeypatch.setattr(G,"node",module.DenoFilmGrain)
    frames=torch.full((9,64,96,3),.45)
    cfg={"enabled":True,"amount":6,"seed":45}
    whole=G.apply_all(frames,cfg,chunk=9)
    pieces=G.apply_all(frames,cfg,chunk=2)
    assert torch.equal(whole,pieces)
    assert not torch.equal(frames,whole)
    assert torch.all(frames==.45)
    assert whole.min()>=0 and whole.max()<=1
    master=str(tmp_path/"master.mp4")
    media.write_mp4(master,frames,fps=24)
    plan={"project_dir":str(tmp_path),"sources":[{"path":master,"frames":9,"overlap":0,"link":"start","colour_key":None}],
          "width":96,"height":64,"fps":24,"frames":9,"studio":False,"export_film_grain":G.normalize(cfg)}
    dest=str(tmp_path/"grain.mp4")
    audio={"waveform":torch.zeros(1,2,18000),"sample_rate":48000}
    assert pipe.smart_render(plan,dest,audio) is None
    pipe.render(plan,dest,audio,encoder="cpu")
    info=media.video_info(dest)
    assert info["frames"]==9 and info["has_audio"]


@pytest.mark.parametrize("case,mode", [("A","split"),("B","clean"),("C","tiled")])
def test_deno_matrix_inherits_luna_at_runtime(case,mode,monkeypatch,tmp_path):
    import json
    from pathlib import Path
    from h3s import h3s_models as M
    monkeypatch.setenv("COMFYUI_PATH",str(tmp_path))
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]/"dev"/"experiments"))
    import deno_high_matrix as matrix
    payload=matrix.build("10eros",case,6)
    p=json.loads(payload["prompt"]["88"]["inputs"]["project"])
    assert p["run"]["kind"]==""
    assert p["settings"]["final_mode"]=="luna"
    assert p["settings"]["high_mode"]==mode
    # Observe the real backend's normalized settings AFTER its run.kind override,
    # before model resolution or CUDA allocations. This catches the original bug.
    class ReachedResolver(Exception):pass
    def resolve(proj,*args,**kwargs):
        assert proj["settings"]["final_mode"]=="luna"
        assert proj["settings"]["high_mode"]==mode
        assert C.run_kind(proj["settings"])=="full"
        raise ReachedResolver
    monkeypatch.setattr(M,"Resolver",resolve)
    monkeypatch.setattr(gen.upscale,"env_tag",lambda *a,**kw:"test-upscale")
    monkeypatch.setattr(gen,"model_signature",lambda *a,**kw:"test-model")
    with pytest.raises(ReachedResolver):
        gen._run_project(None,None,None,p)


def test_extend_matrix_does_not_override_luna(monkeypatch,tmp_path):
    from pathlib import Path
    monkeypatch.setenv("COMFYUI_PATH",str(tmp_path))
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]/"dev"/"experiments"))
    import extend_modes_matrix as matrix
    _,_,p=matrix.build("10eros","luna","lock2",3,124,1.0)
    n=C.normalize_project(p)
    assert n["run"]["kind"]==""
    assert n["settings"]["final_mode"]=="luna"
    assert all(s["link"]=="extend" for s in n["segments"][1:])
