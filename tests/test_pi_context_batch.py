"""CPU contract coverage for the pi continuation experiment batch."""
import copy
import json
import pytest
import torch
from h3s import h3s_pi_context as P, h3s_core as C


class Encoder:
    def __init__(self):
        self.calls=[]
    def encode(self, pixels):
        self.calls.append(pixels.clone())
        return torch.full((1,24,C.latent_t(len(pixels)),pixels.shape[1]//16,pixels.shape[2]//16),float(pixels.mean()))


def test_rgb_taper_noise_is_deterministic_and_does_not_modify_source():
    frames=torch.full((22,16,16,3),.4)
    before=frames.clone()
    out=P.prepared_pixels(frames,"taper_noise","stable")
    assert torch.equal(out,P.prepared_pixels(frames,"taper_noise","stable"))
    assert not torch.equal(out,P.prepared_pixels(frames,"taper_noise","other"))
    assert torch.equal(frames,before)
    assert out[0].std() > out[-1].std()
    assert 0 <= out.min() and out.max() <= 1


def test_color_anchor_is_bounded_and_moves_towards_reference():
    frames=torch.full((22,16,16,3),.6)
    reference=torch.full_like(frames,.3)
    out=P.prepared_pixels(frames,"color_anchor",anchor_stats=P.rgb_stats(reference))
    assert torch.allclose(out,torch.full_like(out,.56),atol=.001)
    assert torch.all(frames==.6)
    with pytest.raises(ValueError):
        P.prepared_pixels(frames,"color_anchor")


def test_history_anchor_alignment_and_cache(tmp_path):
    frames=torch.linspace(0,1,56).reshape(-1,1,1,1).expand(-1,32,32,3)
    video=torch.zeros(1,24,C.latent_t(56),2,2)
    enc=Encoder()
    a=P.cached_context(tmp_path,"prev",enc,video,22,56,"history_anchor",frames=frames)
    guide=a["pi_history"]
    assert guide["history_frames"] == 22
    assert guide["history"].shape[2] == C.latent_t(22)
    assert guide["anchor"].shape[2] == C.latent_t(5)
    assert torch.equal(enc.calls[0],(frames[12:34]*255).round()/255)
    assert torch.equal(enc.calls[1],(frames[34:39]*255).round()/255)
    b=P.cached_context(tmp_path,"prev",enc,video,22,56,"history_anchor",load_frames=lambda:pytest.fail("cache missed"))
    assert torch.equal(guide["history"],b["pi_history"]["history"])
    assert torch.equal(guide["anchor"],b["pi_history"]["anchor"])
    assert len(enc.calls)==2
    assert P.history_size(39,22)==5
    with pytest.raises(ValueError):
        P.history_size(22,22)


@pytest.mark.parametrize("mode",["taper_noise","color_anchor"])
def test_prepared_cache_separate_and_resume(tmp_path,mode):
    frames=torch.linspace(.2,.8,56).reshape(-1,1,1,1).expand(-1,32,32,3)
    video=torch.zeros(1,24,C.latent_t(56),2,2)
    enc=Encoder()
    opts=dict(anchor_key="first",anchor_stats=P.rgb_stats(frames[:22])) if mode=="color_anchor" else {}
    a=P.cached_context(tmp_path,"prev",enc,video,22,56,mode,frames=frames,**opts)["pi_rgb_tail"]
    b=P.cached_context(tmp_path,"prev",enc,video,22,56,mode,load_frames=lambda:pytest.fail("cache missed"),**opts)["pi_rgb_tail"]
    assert a.shape==(1,24,C.latent_t(22),2,2)
    assert torch.equal(a,b)
    assert len(enc.calls)==1
    if mode=="color_anchor":
        P.cached_context(tmp_path,"prev",enc,video,22,56,mode,frames=frames,anchor_key="other",anchor_stats=P.rgb_stats(frames[-22:]))
        assert len(enc.calls)==2
    with pytest.raises(RuntimeError,match="master missing"):
        P.cached_context(tmp_path,"missing",enc,video,22,56,mode,**opts)


def test_adapter_tensor_header_contract(tmp_path):
    def write(name, keys):
        p=tmp_path/name
        h=json.dumps({k:{"dtype":"BF16","shape":[1],"data_offsets":[0,2]} for k in keys}).encode()
        p.write_bytes(len(h).to_bytes(8,"little")+h)
        return p
    dwd=write("wrong_name.safetensors",["foo.weight","dwd_pixel_refiner.weight"])
    plain=write("dwd_name.safetensors",["foo.weight"])
    P.validate_adapter(dwd,False)
    P.validate_adapter(plain,True)
    with pytest.raises(ValueError,match="adapter tensors indicate"):
        P.validate_adapter(dwd,True)
    with pytest.raises(ValueError,match="adapter tensors indicate"):
        P.validate_adapter(plain,False)
    from h3s import h3s_gen as G
    assert G.piflow_adapter_name({"pi_nondwd":True},4)=="pi_h3_4step_adapter.safetensors"


def test_modes_fail_closed():
    base={"piflow_steps":4,"final_mode":"full","piflow_reencode_overlap":True,"latent_norm":"off","context_carry":"latent","continuation_method":"h3studio","lock_overlap":True,"audio_seam_lock":True}
    P.validate_settings(dict(base,pi_context_prepare="color_anchor"))
    P.validate_settings(dict(base,pi_context_prepare="history_anchor",context_carry="keyframe",continuation_method="overlap",lock_overlap=False))
    for changes in ({"pi_context_prepare":"history_anchor"},{"pi_context_prepare":"taper_noise","piflow_reencode_overlap":False},{"pi_context_prepare":"color_anchor","latent_norm":"channel"},{"pi_nondwd":True},{"pi_audio_guide_only":True,"audio_seam_lock":False}):
        with pytest.raises(ValueError):
            P.validate_settings(dict(base,**changes))


def test_history_and_audio_guide_conditioning(monkeypatch):
    from h3s import h3s_gen as G
    from fakes import FakeClip,FakeVAE
    import comfy.model_management
    monkeypatch.setattr(comfy.model_management,"intermediate_device",lambda:torch.device("cpu"))
    p=C.normalize_project({"id":"pi_history","settings":{"piflow_steps":4,"piflow_reencode_overlap":True,"pi_context_prepare":"history_anchor","pi_audio_guide_only":True,"context_carry":"keyframe","continuation_method":"overlap","lock_overlap":False,"res_mode":"custom","width":96,"height":64,"overlap_blocks":1},
                          "segments":[{"id":"a","frames":56,"prompt":"one"},{"id":"b","frames":56,"link":"extend","prompt":"two"}]})
    items=C.plan(p);w,h=C.work_resolution(p["settings"],"full")
    assert items[1]["overlap"]==22
    v=torch.ones(1,24,items[0]["latent_t"],h//16,w//16)
    a=torch.ones(1,32,2,items[0]["audio_t"])
    history=torch.full((1,24,C.latent_t(22),h//16,w//16),.2)
    anchor=torch.full((1,24,C.latent_t(5),h//16,w//16),.3)
    prev={"v":v,"a":a,"pi_history":{"history":history,"anchor":anchor,"history_frames":22},"last_frame":None}
    class ReachedConditioning(Exception):pass
    def inspect(cond,kfs):
        vk=[k for k in kfs if k.get("latent") is not None]
        assert len(vk)==2 and vk[0]["resolved_frame_index"]==-22 and vk[1]["resolved_frame_index"]==0
        assert torch.equal(vk[0]["latent"],history)
        assert torch.equal(vk[1]["latent"],anchor)
        assert any(k.get("audio_latent") is not None for k in kfs)
        raise ReachedConditioning
    monkeypatch.setattr(G,"encode_cond",lambda *a,**kw:[])
    monkeypatch.setattr(G,"add_keyframes",inspect)
    with pytest.raises(ReachedConditioning):
        G._sample_segment(None,FakeClip(),FakeVAE(),p,1,items,prev,[])


def test_scene_anchor_frame_is_detached_and_quantized():
    frames=torch.rand(3,16,16,3)
    image=P.scene_ref_frame(frames)
    assert image.shape==(1,16,16,3)
    assert torch.equal(image,(frames[:1]*255).round()/255)
    before=image.clone()
    frames.zero_()
    assert torch.equal(image,before)


def test_scene_start_and_reference_dependency():
    p=C.normalize_project({"settings":{"piflow_steps":4,"pi_scene_ref":True,"continuity_ref":False,"overlap_blocks":1},
        "segments":[{"id":"a","frames":56,"link":"cut"},{"id":"b","frames":56,"link":"extend"},
                    {"id":"c","frames":56,"link":"cut"},{"id":"d","frames":56,"link":"extend"}]})
    items=C.plan(p)
    assert [C.pi_scene_start(items,i) for i in range(4)] == [0,0,2,2]
    parts=[]
    keys=C.segment_keys(p,kind="full",parts=parts)
    assert parts[1]["pi_anchor_ref_v1"]==keys[0]
    assert parts[3]["pi_anchor_ref_v1"]==keys[2]
    assert "pi_anchor_ref_v1" not in parts[0]
    assert "pi_anchor_ref_v1" not in parts[2]


def test_fixed_scene_ref_guard():
    P.validate_settings({"piflow_steps":4,"pi_scene_ref":True,"continuity_ref":False})
    with pytest.raises(ValueError,match="Fixed Scene Ref"):
        P.validate_settings({"piflow_steps":4,"pi_scene_ref":True,"continuity_ref":True})


def test_fixed_scene_reference_added_to_conditioning(monkeypatch):
    from h3s import h3s_gen as G
    from fakes import FakeClip,FakeVAE
    import comfy.model_management
    monkeypatch.setattr(comfy.model_management,"intermediate_device",lambda:torch.device("cpu"))
    p=C.normalize_project({"id":"pi_scene","settings":{"piflow_steps":4,"pi_scene_ref":True,"context_carry":"latent","continuity_ref":False,"continuation_method":"overlap","lock_overlap":False,"res_mode":"custom","width":96,"height":64,"overlap_blocks":1},
        "segments":[{"id":"a","frames":56,"prompt":"one"},{"id":"b","frames":56,"link":"extend","prompt":"two"}]})
    items=C.plan(p);w,h=C.work_resolution(p["settings"],"full")
    v=torch.ones(1,24,items[0]["latent_t"],h//16,w//16)
    a=torch.ones(1,32,2,items[0]["audio_t"])
    orig=torch.full((1,h,w,3),.2)
    anchor=torch.full_like(orig,.4)
    prev={"v":v,"a":a,"pi_scene_ref":anchor,"last_frame":None}
    class ReachedConditioning(Exception):pass
    def inspect(clip,vae,prompt,images,*args,**kw):
        assert len(images)==2 and images[0] is orig and images[1] is anchor
        assert "<Picture 2> is the first frame" in prompt
        raise ReachedConditioning
    monkeypatch.setattr(G,"encode_cond",inspect)
    with pytest.raises(ReachedConditioning):
        G._sample_segment(None,FakeClip(),FakeVAE(),p,1,items,prev,[orig])


def test_history_first_rgb_and_audio(tmp_path):
    class StillEncoder(Encoder):
        def encode(self,pixels):
            self.calls.append(pixels.clone())
            t=1 if len(pixels)==1 else C.latent_t(len(pixels))
            return torch.full((1,24,t,pixels.shape[1]//16,pixels.shape[2]//16),float(pixels.mean()))
    f=torch.linspace(0,1,56).reshape(-1,1,1,1).expand(-1,32,32,3)
    v=torch.zeros(1,24,C.latent_t(56),2,2)
    enc=StillEncoder()
    a=P.cached_context(tmp_path,"prev",enc,v,22,56,"history_first",frames=f)["pi_history"]
    assert a["history"].shape[2]==5 and a["anchor"].shape[2]==1
    assert a["history_frames"]==17
    assert torch.equal(enc.calls[0][:17],(f[17:34]*255).round()/255)
    assert torch.equal(enc.calls[1],(f[34:35]*255).round()/255)
    b=P.cached_context(tmp_path,"prev",enc,v,22,56,"history_first",load_frames=lambda:pytest.fail("cache missed"))["pi_history"]
    assert torch.equal(a["history"],b["history"])
    assert len(enc.calls)==2
    audio=torch.arange(C.audio_len(56)).reshape(1,1,1,-1).expand(1,32,2,-1).float()
    ag=P.history_first_audio(audio,56,22)
    assert ag[0]["resolved_frame_index"]==-17 and ag[1]["resolved_frame_index"]==0
    assert torch.equal(ag[0]["audio_latent"],audio[...,28:57])
    assert torch.equal(ag[1]["audio_latent"],audio[...,57:58])
    with pytest.raises(ValueError): P.history_first_indices(56,39)


def test_history_first_conditioning(monkeypatch):
    from h3s import h3s_gen as G
    from fakes import FakeClip,FakeVAE
    import comfy.model_management
    from comfy.ldm.minimax.model import PackedLayout, FRAME_RESCALE
    monkeypatch.setattr(comfy.model_management,"intermediate_device",lambda:torch.device("cpu"))
    p=C.normalize_project({"id":"pi_history_first","settings":{"piflow_steps":4,"piflow_reencode_overlap":True,"pi_context_prepare":"history_first","pi_audio_guide_only":True,"context_carry":"keyframe","continuity_ref":False,"continuation_method":"overlap","lock_overlap":False,"res_mode":"custom","width":96,"height":64,"overlap_blocks":1},
                          "segments":[{"id":"a","frames":56,"prompt":"one"},{"id":"b","frames":56,"link":"extend","prompt":"two"}]})
    P.validate_settings(p["settings"])
    items=C.plan(p);w,h=C.work_resolution(p["settings"],"full")
    v=torch.ones(1,24,items[0]["latent_t"],h//16,w//16)
    a=torch.ones(1,32,2,items[0]["audio_t"])
    history=torch.full((1,24,5,h//16,w//16),.2)
    anchor=torch.full((1,24,1,h//16,w//16),.3)
    prev={"v":v,"a":a,"pi_history":{"history":history,"anchor":anchor,"history_frames":17},"last_frame":None}
    class ReachedConditioning(Exception):pass
    def inspect(cond,kfs):
        assert len(kfs)==4 and [k["resolved_frame_index"] for k in kfs]==[-17,0,-17,0]
        assert torch.equal(kfs[0]["latent"],history) and torch.equal(kfs[1]["latent"],anchor)
        layout=PackedLayout(10,items[1]["latent_t"],h//16,w//16,items[1]["audio_t"],keyframes=kfs)
        segments=layout.segments
        bykind={kind:(a,b) for a,b,kind in segments}
        video_start=bykind["video"][0]
        cond=[x for x in segments if x[2]=="cond"]
        assert len(cond)==2
        t0=layout.position_ids[video_start,0]
        assert torch.isclose(layout.position_ids[cond[0][0],0],t0-17*FRAME_RESCALE)
        assert torch.isclose(layout.position_ids[cond[1][0],0],t0)
        raise ReachedConditioning
    monkeypatch.setattr(G,"encode_cond",lambda *a,**kw:[])
    monkeypatch.setattr(G,"add_keyframes",inspect)
    with pytest.raises(ReachedConditioning):
        G._sample_segment(None,FakeClip(),FakeVAE(),p,1,items,prev,[])
    with pytest.raises(ValueError):P.validate_settings(dict(p["settings"],pi_audio_guide_only=False))


@pytest.mark.parametrize("mode",P.FREQ_MODES)
def test_frequency_anchor_cache_and_bounds(tmp_path,mode):
    y,x=torch.meshgrid(torch.arange(32),torch.arange(32),indexing="ij")
    pattern=((x+y)%2).float()*2-1
    ref=(.5+.04*pattern)[None,:,:,None].expand(5,-1,-1,3)
    frames=(.5+.18*pattern)[None,:,:,None].expand(56,-1,-1,3).clone()
    stats=P.frequency_stats(ref)
    before=frames.clone()
    out=P.prepared_pixels(frames[-22:],mode,anchor_stats=stats)
    assert torch.equal(frames,before)
    assert out.shape==frames[-22:].shape and torch.isfinite(out).all()
    assert P.frequency_stats(out)["rms"][0] < P.frequency_stats(frames)["rms"][0]
    assert out.min()>=0 and out.max()<=1
    assert torch.allclose(P.prepared_pixels(ref,mode,anchor_stats=stats),ref,atol=.002)
    v=torch.zeros(1,24,C.latent_t(56),2,2)
    enc=Encoder()
    a=P.cached_context(tmp_path,"prev",enc,v,22,56,mode,frames=frames,anchor_key="first",anchor_stats=stats)
    b=P.cached_context(tmp_path,"prev",enc,v,22,56,mode,load_frames=lambda:pytest.fail("cache missed"),anchor_key="first",anchor_stats=stats)
    assert torch.equal(a["pi_rgb_tail"],b["pi_rgb_tail"]) and len(enc.calls)==1
    assert list((tmp_path/"cache"/"pi_context_v2").rglob("*.pt"))
    with pytest.raises(ValueError):P.prepared_pixels(frames,mode)


def test_frequency_anchor_guards():
    s={"piflow_steps":4,"piflow_reencode_overlap":True,"latent_norm":"off","context_carry":"latent","continuation_method":"overlap","lock_overlap":False,"pi_scene_ref":True,"continuity_ref":False,"pi_context_prepare":"freq_anchor_h25"}
    P.validate_settings(s)
    for k,v in [("lock_overlap",True),("pi_scene_ref",False),("context_carry","both"),("latent_norm","texture"),("ld_context","native")]:
        with pytest.raises(ValueError):P.validate_settings(dict(s,**{k:v}))


@pytest.mark.parametrize("mode",P.local.MODES)
def test_local_anchor_context_cache(tmp_path,mode):
    f=torch.zeros(1,64,64,3)
    f[:]=torch.tensor([.15,.28,.40])
    f[:,8:56,8:56]=torch.tensor([.70,.52,.36])
    ref=f.expand(5,-1,-1,-1).clone()
    frames=f.expand(56,-1,-1,-1).clone()
    frames[:,24:38,24:38]+=torch.tensor([.20,.12,.08])
    before=frames.clone()
    stats=P.scene_stats(ref,mode)
    assert stats["available"]
    out,info=P.local.correct(frames,mode,stats)
    assert torch.equal(before,frames) and torch.equal(out[:,:6],frames[:,:6])
    assert out.shape==frames.shape and torch.isfinite(out).all()
    assert info["mean"]["mask_mean"]<=.35001
    assert info["mean"]["luma_mean_abs"]>0
    assert info["mean"]["rgb_delta_mean"]>0
    assert info["mean"]["chroma_mean_abs"]>0 if mode!=P.local.MODES[0] else info["mean"]["chroma_mean_abs"]==0
    if mode in P.local.MODES[:2]: assert info["mean"]["hotspot_mean_abs"]==0
    assert 0<=out.min() and out.max()<=1
    v=torch.zeros(1,24,C.latent_t(56),4,4)
    enc=Encoder()
    a=P.cached_context(tmp_path,"prev",enc,v,22,56,mode,frames=frames,anchor_key="first",anchor_stats=stats)
    b=P.cached_context(tmp_path,"prev",enc,v,22,56,mode,load_frames=lambda:pytest.fail("cache missed"),anchor_key="first",anchor_stats=stats)
    assert torch.equal(a["pi_rgb_tail"],b["pi_rgb_tail"]) and len(enc.calls)==1
    paths=list((tmp_path/"cache"/"pi_context_v3").rglob("*.pt"))
    assert len(paths)==1 and "local_metrics" in torch.load(paths[0],weights_only=True)
    s={"piflow_steps":4,"piflow_reencode_overlap":True,"latent_norm":"off","context_carry":"latent","continuation_method":"overlap","lock_overlap":False,"pi_scene_ref":True,"continuity_ref":False,"pi_context_prepare":mode}
    P.validate_settings(s)
    assert C.normalize_project({"settings":s})["settings"]["pi_context_prepare"]==mode
    with pytest.raises(ValueError): P.validate_settings(dict(s,lock_overlap=True))


def test_local_anchor_missing_candidates_is_noop():
    f=torch.full((5,32,32,3),.4)
    stats=P.scene_stats(f,P.local.MODES[0])
    out,info=P.local.correct(f,P.local.MODES[0],stats)
    assert not stats["available"] and torch.equal(f,out) and "skipped" in info

def test_local_anchor_highlight_ablation():
    ref=torch.tensor([.70,.52,.36]).reshape(1,1,1,3).expand(5,64,64,3).clone()
    frames=ref[:1].clone()
    frames[:,28:36,28:36]+=.12
    stats=P.scene_stats(ref,P.local.MODES[2])
    plain,m0=P.local.correct(frames,P.local.MODES[1],stats)
    hot,m1=P.local.correct(frames,P.local.MODES[2],stats)
    assert m0["mean"]["hotspot_mean_abs"]==0
    assert m1["mean"]["hotspot_mean_abs"]>0
    assert hot[:,28:36,28:36].mean()<plain[:,28:36,28:36].mean()


def test_wangp_window_recycles_aligned_boundary_and_restores(tmp_path):
    W=P.wangp
    frames=torch.linspace(0,1,56).reshape(-1,1,1,1).expand(-1,32,32,3)
    v=torch.zeros(1,24,C.latent_t(56),2,2)
    a=torch.arange(C.audio_len(56)).float().reshape(1,1,1,-1).expand(1,32,2,-1)
    class StillEncoder(Encoder):
        def encode(self,pixels):
            if len(pixels)==1:
                self.calls.append(pixels.clone())
                return torch.full((1,24,1,pixels.shape[1]//16,pixels.shape[2]//16),float(pixels.mean()))
            return super().encode(pixels)
    enc=StillEncoder()
    d=P.cached_context(tmp_path,"prev",enc,v,22,56,W.MODE,frames=frames)["pi_wangp"]
    assert torch.equal(enc.calls[0],(frames[34:]*255).round()/255)
    assert torch.equal(enc.calls[1],(frames[51:52]*255).round()/255)
    assert d["history"].shape[2]==5 and d["anchor"].shape[2]==1
    assert torch.equal(d["prefix_rgb"],(frames[34:51]*255).round().byte())
    cached=P.cached_context(tmp_path,"prev",enc,v,22,56,W.MODE,load_frames=lambda:pytest.fail("cache missed"))["pi_wangp"]
    assert len(enc.calls)==2 and torch.equal(cached["prefix_rgb"],d["prefix_rgb"])
    it={"frames":56,"latent_t":C.latent_t(56),"audio_t":C.audio_len(56),"overlap":22,"start":34}
    win=W.window(it,56,a,d)
    assert win["frames"]==39 and win["noise_start"]==51
    assert len(win["keyframes"])==4
    pixels=torch.ones(39,32,32,3)
    out,ov,oa=W.restore(win,pixels,torch.ones(1,24,win["latent_t"],2,2),torch.zeros(1,32,2,win["audio_t"]),it)
    assert len(out)==56 and ov.shape==v.shape and oa.shape==a.shape
    assert torch.equal(out[:17],d["prefix_rgb"].float()/255)
    assert torch.equal(out[17:],pixels)
    assert torch.equal(oa[...,:win["audio_prefix"].shape[-1]],win["audio_prefix"])

def test_wangp_window_layout_positions():
    from types import SimpleNamespace
    W=P.wangp
    segments=[(0,1,"text"),(1,2,"cond"),(2,3,"cond"),(3,4,"cond_audio"),(4,5,"cond_audio"),(5,6,"ref_img"),(6,7,"audio"),(7,8,"video")]
    original=SimpleNamespace(segments=segments,position_ids=torch.zeros(8,3,dtype=torch.float64))
    shifted=W.shifted_layout(original)
    assert not original.position_ids.any()
    assert shifted.position_ids[0,0]==0 and shifted.position_ids[5,0]==0
    assert torch.allclose(shifted.position_ids[[1,2,3,4,6,7],0],torch.full((6,),17*5/3,dtype=torch.float64))
    assert not shifted.position_ids[:,1:].any()


def test_wangp_real_packed_layout():
    from comfy.ldm.minimax.model import PackedLayout
    W=P.wangp
    keyframes=[{"resolved_frame_index":-17,"latent":torch.zeros(1,24,5,2,2)},
               {"resolved_frame_index":0,"latent":torch.zeros(1,24,1,2,2)},
               {"resolved_frame_index":-17,"audio_latent":torch.zeros(1,32,2,28)},
               {"resolved_frame_index":0,"audio_latent":torch.zeros(1,32,2,2)}]
    refs=[{"kind":"image","latent_h":2,"latent_w":2}]
    layout=PackedLayout(10,12,2,2,65,keyframes=keyframes,refs=refs)
    shifted=W.shifted_layout(layout)
    spans={}
    for start,end,kind in shifted.segments:
        spans.setdefault(kind,[]).append((start,end))
    assert shifted.position_ids[spans["ref_img"][0][0],0]==10
    assert torch.isclose(shifted.position_ids[spans["cond"][0][0],0],torch.tensor(11.,dtype=torch.float64))
    target=shifted.position_ids[spans["video"][0][0],0]
    assert torch.isclose(target,torch.tensor(11+17*5/3,dtype=torch.float64))
    assert shifted.position_ids[spans["cond"][1][0],0]==target
    assert shifted.position_ids[spans["audio"][0][0],0]==target
    assert shifted.position_ids[spans["cond_audio"][1][0],0]==target
    hook=W.LayoutHook(lambda _:None)
    payload={"layout":layout}
    assert hook.apply(lambda **kw:kw["minimax_payload"]["layout"],minimax_payload=payload).position_ids.equal(shifted.position_ids)
    hook.verify()
    assert payload["layout"] is layout
    s={"piflow_steps":4,"piflow_reencode_overlap":True,"latent_norm":"off","context_carry":"keyframe","continuation_method":"overlap","lock_overlap":False,"pi_scene_ref":False,"continuity_ref":False,"pi_audio_guide_only":True,"pi_context_prepare":W.MODE}
    P.validate_settings(s)
    assert C.normalize_project({"settings":s})["settings"]["pi_context_prepare"]==W.MODE
    with pytest.raises(ValueError): P.validate_settings(dict(s,lock_overlap=True))


def test_pi_scene_ref_normalization_conflict():
    p=C.normalize_project({"settings":{"piflow_steps":4,"pi_scene_ref":True,"continuity_ref":True}})
    assert p["settings"]["pi_scene_ref"] is True
    assert p["settings"]["continuity_ref"] is False
    P.validate_settings(p["settings"])
    p=C.normalize_project({"settings":{"piflow_steps":0,"pi_scene_ref":True,"continuity_ref":True}})
    assert p["settings"]["pi_scene_ref"] is False
    assert p["settings"]["continuity_ref"] is True
