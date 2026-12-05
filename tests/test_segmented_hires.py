import copy
import json
import shutil
import subprocess
from pathlib import Path
import pytest
import torch
from h3s import h3s_core as C, h3s_segmented as S, h3s_gen as G

@pytest.mark.parametrize("sec,overlap",[(s,o) for s in (2,3,5) for o in (5,22)])
def test_windows_cover_exact_grid(sec,overlap):
    for frames in (5,22,39,56,73,90,124,141,294,719):
        T=C.latent_t(frames);A=C.audio_len(frames)
        ws=S.windows(T,A,sec,overlap)
        assert ws[0][0]==0 and ws[-1][1]==T and ws[-1][3]==A
        assert all(v0%5==0 and (v1-v0-2)%5==0 and 0<=a0<a1<=A for v0,v1,a0,a1 in ws)
        assert all(x[1]-y[0]==C.latent_t(overlap) and x[3]>=y[2] for x,y in zip(ws,ws[1:]))
        assert max(v1-v0 for v0,v1,_,_ in ws)<=C.latent_t({2:56,3:73,5:124}[sec])
        v=torch.randn(1,24,T,2,2);a=torch.randn(1,32,2,A)
        prev=torch.full((1,24,7,2,2),42.)
        prefix=min(T,7)
        seen=[]
        def sample(x,ac,lock,v0,a0):
            if seen:assert lock>0
            seen.append((v0,lock))
            # Deliberately corrupt even the locked prefix and mutate the audio.
            ac.zero_();x.add_(100)
            return x
        out,aa=S.refine_windows(v,a,ws,lambda x:x.clone(),sample,prev,prefix,.5)
        assert out.shape==v.shape and torch.equal(out[:,:,:prefix],prev[:,:,-prefix:])
        assert torch.equal(aa,a) and torch.equal(v, v.clone())
        assert len(seen)==len(ws)

def test_tone_anchor_is_local_and_bounded():
    x=torch.randn(1,24,12,4,4)
    y=x*1.1+.1
    z=S.tone_anchor(y,x,1.)
    assert torch.allclose(x,z,atol=2e-5)
    assert torch.equal(S.tone_anchor(y,x,0.),y)

def project():
    return C.normalize_project({"id":"segmented","settings":{"final_mode":"refine","segmented_refine":True,"segmented_draft_mp":.25,"res_mode":"custom","width":672,"height":1184,"steps":4,"lock_overlap":True,"continuation_method":"overlap","overlap_blocks":1},"segments":[{"id":"a","frames":124},{"id":"b","frames":141,"link":"extend"}]})

def test_settings_and_cache_independence(tmp_path):
    p=project();s=p["settings"]
    assert s["segmented_window_sec"]==5 and s["segmented_overlap_frames"]==5
    assert C.work_resolution(s,"draft")==(384,672)
    d=C.segment_keys(p,kind="draft");r=C.segment_keys(p,kind="refine")
    q=copy.deepcopy(p);q["settings"]["segmented_window_sec"]=2
    assert C.segment_keys(q,kind="draft")==d and C.segment_keys(q,kind="refine")!=r
    q=copy.deepcopy(p);q["settings"]["segmented_vram_gb"]=24
    assert C.segment_keys(q,kind="refine")==r
    q["settings"]["width"]=1344;q["settings"]["height"]=2368
    assert C.work_resolution(q["settings"],"draft")==C.work_resolution(s,"draft")
    assert C.segment_keys(q,kind="draft")==d
    if shutil.which("node"):
        js=Path(__file__).resolve().parents[1]/"web/js/h3s_core.js"
        test=tmp_path/"test.mjs"
        test.write_text("import * as C from "+json.dumps(js.as_uri())+";\nconst p=C.normalizeProject("+json.dumps(p)+"); const d=C.segmentSigs(p,'draft'); const r=C.segmentSigs(p,'refine'); console.log(JSON.stringify({s:p.settings,w:C.workResolution(p.settings,'draft')}));",encoding="utf-8")
        res=subprocess.run(["node",str(test)],capture_output=True,text=True,encoding="utf-8",timeout=20)
        assert res.returncode==0,res.stderr
        data=json.loads(res.stdout)
        assert data["s"]==s and data["w"]==list(C.work_resolution(s,"draft"))

def test_refine_run_preserves_audio_and_predecessor(monkeypatch):
    from h3s import h3s_upscale as up
    import comfy.nested_tensor
    p=project();p["settings"].update(width=320,height=192,segmented_draft_mp=.05,segmented_window_sec=2,segmented_tone_strength=0)
    its=C.plan(p);it=its[1];T=it["latent_t"];A=it["audio_t"]
    v=torch.randn(1,24,T,2,2);a=torch.randn(1,32,2,A)
    prev=torch.randn(1,24,37,12,20)
    class Model:
        def clone(self):return self
    monkeypatch.setattr(G,"holder_cards",lambda *a,**k:None)
    monkeypatch.setattr(G,"encode_cond",lambda *a,**k:[])
    monkeypatch.setattr(G,"apply_shift",lambda m,*a:m)
    monkeypatch.setattr(G,"pass_sigmas",lambda *a:torch.tensor([.9,.63,.31,0.]))
    monkeypatch.setattr(G,"check_custom_sigmas",lambda *a:None)
    calls=[]
    def sampler(*args,**kw):
        video,audio=args[8].unbind()
        vm,am=kw["noise_mask"].unbind()
        assert torch.count_nonzero(am)==0 and vm.shape[2]<=17
        calls.append(vm.clone())
        return comfy.nested_tensor.NestedTensor((video+1,audio+10))
    monkeypatch.setattr(G,"sample_pass",sampler)
    out,aa=S.run(Model(),None,None,p,1,its,{"v":v,"a":a}, {"v":prev},[],[],{"last_frame":torch.zeros(1,32,32,3)})
    assert len(calls)>1
    assert torch.equal(out[:,:,:7],prev[:,:,-7:])
    assert torch.equal(aa,a)

def test_windowed_decode_exact_length(monkeypatch):
    p=project();s=p["settings"];s["segmented_window_sec"]=2
    v=torch.zeros(1,24,42,2,2);prev=torch.zeros(1,24,37,2,2)
    calls=[]
    def decoder(vae,z):
        calls.append(z.shape[2]);return torch.ones(C.frames_for_latent(z.shape[2]),32,32,3)
    monkeypatch.setattr(G,"decode_video",decoder)
    out=S.decode(None,v,s,prev,22)
    assert len(out)==C.frames_for_latent(42)
    assert len(calls)>1 and max(calls)<=22
