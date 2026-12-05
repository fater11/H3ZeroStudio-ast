import copy,json,subprocess
from pathlib import Path
import pytest,torch
from h3s import h3s_lf_pi as P,h3s_native_continue as L,h3s_core as C,h3s_gen as G
from test_gen import patcher
from fakes import FakeClip,FakeVAE

def project(mode="lf_pi_protected",nondwd=False):
    return C.normalize_project({"id":"lfpi","settings":{"continuation_method":mode,"context_carry":"latent",
        "piflow_steps":4,"piflow_reencode_overlap":not nondwd,"pi_nondwd":nondwd,
        "final_mode":"full","quality":"final","steps":4,"cfg":1,"sampler":"euler","scheduler":"simple",
        "res_mode":"custom","width":96,"height":64,"audio_context_sec":0,"level_lock":False,"lock_overlap":True},
        "segments":[{"id":"a","frames":39,"prompt":"one"},{"id":"b","frames":56,"link":"extend","overlap_blocks":1,"prompt":"two"}]})

@pytest.mark.parametrize("mode",P.MODES)
@pytest.mark.parametrize("nondwd",[False,True])
def test_isolated_guard(mode,nondwd):
    p=project(mode,nondwd);s=p["settings"]
    P.validate_settings(s)
    with pytest.raises(ValueError): L.validate(s,"full",None,None,False,"t2v")
    for bad in (dict(piflow_steps=0),dict(pi_masked_hold=True),dict(pi_dynamic_mask=True),dict(piflow_reencode_overlap=nondwd),dict(anchor=.2)):
        with pytest.raises(ValueError):P.validate_settings(dict(s,**bad))
    q=copy.deepcopy(p);q["settings"]["continuation_method"]="lf_pi_guide" if mode=="lf_pi_protected" else "lf_pi_protected"
    assert C.plan(p)==C.plan(q)
    assert C.segment_keys(p)[1]!=C.segment_keys(q)[1]
    assert C.continuity_picture(p,1)==0

@pytest.mark.parametrize("mode",P.MODES)
@pytest.mark.parametrize("nondwd",[False,True])
def test_native_sampling_route(mode,nondwd,patcher,monkeypatch):
    # Tiny real native H3 sampler; pi adapter weights and DWD decode are stubs.
    # This proves routing/guard/masks, NOT visual quality of the actual adapter.
    import nodes
    p=project(mode,nondwd);items=C.plan(p);ov=items[1]["overlap"];n=C.latent_t(ov)
    w,h=C.work_resolution(p["settings"],"full")
    v=torch.randn(1,24,items[0]["latent_t"],h//16,w//16)
    a=torch.randn(1,32,2,items[0]["audio_t"])
    clean=torch.full((1,24,n,h//16,w//16),.25)
    rgb=torch.rand(ov,h,w,3)
    prev={"v":v,"a":a,"last_frame":None,"pi_rgb_tail":clean,"lf_pi_rgb_tail":rgb}
    before=v.clone();before_a=a.clone()
    monkeypatch.setattr(G,"piflow_patch_and_sigmas",lambda m,*args:(m,torch.tensor([1.,.75,.5,.25,0.])))
    class Decoder:
        def decode(self,samples):
            return (torch.full((items[1]["frames"],h,w,3),.75),)
    monkeypatch.setitem(nodes.NODE_CLASS_MAPPINGS,"DWD Decode",Decoder)
    monkeypatch.setitem(G.PIFLOW_RUN,"frames",{})
    out,au=G._sample_segment(patcher,FakeClip(),FakeVAE(),p,1,items,prev,[])
    assert torch.equal(out[:,:,:n],before[:,:,-n:] if nondwd else clean)
    aov=a.shape[-1]-round((items[0]["frames"]-ov)/24*40)
    assert torch.equal(au[...,:aov],before_a[...,-aov:])
    assert torch.equal(v,before) and torch.equal(a,before_a)
    if not nondwd:
        pixels=G.PIFLOW_RUN["frames"][1]
        assert torch.equal(pixels[:ov],rgb)
        assert torch.all(pixels[ov:]==.75)

def test_js_normalization_and_cache(tmp_path):
    p=project();q=project("lf_pi_guide")
    js=Path(__file__).resolve().parents[1]/"web/js/h3s_core.js"
    script=tmp_path/"test.mjs"
    script.write_text("import * as C from "+json.dumps(js.as_uri())+";\\n"
        +"const p=C.normalizeProject("+json.dumps(p)+");const q=C.normalizeProject("+json.dumps(q)+");"
        +"console.log(JSON.stringify({mode:p.settings.continuation_method,carry:p.settings.context_carry,distinct:C.segmentSigs(p)[1]!==C.segmentSigs(q)[1]}));".replace("\\\\n","\\n"),encoding="utf-8")
    # Turn the literal escaped newline into a real newline for the module header.
    script.write_text(script.read_text(encoding="utf8").replace("\\n","\n"),encoding="utf8")
    result=subprocess.run(["node",str(script)],capture_output=True,text=True,encoding="utf8",timeout=20)
    assert result.returncode==0,result.stderr
    assert json.loads(result.stdout)=={"mode":"lf_pi_protected","carry":"latent","distinct":True}
