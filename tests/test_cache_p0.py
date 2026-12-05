"""CPU-only regression for effective continuation and accelerator identities."""
import copy
import json
import shutil
import subprocess
from pathlib import Path

import pytest
from h3s import h3s_core as core
from h3s import h3s_accel as accel

ROOT = Path(__file__).resolve().parents[1]
NODE = shutil.which("node")


def project(**settings):
    return core.normalize_project({"id":"cache_p0", "settings":{
        "seed":424242, "continuation_method":"overlap", "lock_overlap":False,
        "overlap_blocks":1, **settings}, "segments":[
        {"id":f"s{i}", "frames":124, "prompt":f"Scene {i}", "link":link}
        for i,link in enumerate(("cut","extend","extend","cut","extend"))]})


def keys(p,kind="full"):
    return core.segment_keys(p,kind=kind)


def changed(a,b):
    return [i for i,(x,y) in enumerate(zip(a,b)) if x!=y]


@pytest.mark.parametrize("kind",["full","draft","refine"])
def test_context_channels_and_norm_invalidate_only_continuations(kind):
    base=project(); k=keys(base,kind)
    latent=keys(project(context_carry="latent"),kind)
    guide=keys(project(context_carry="keyframe"),kind)
    assert changed(k,latent)==[1,2,4]
    assert changed(k,guide)==[1,2,4]
    assert changed(latent,guide)==[1,2,4]
    variants=[keys(project(latent_norm=x),kind) for x in ("mean","mean_std","full_mean_std")]
    assert [changed(k,x) for x in variants]==[[1,2,4],[1,2,4],[2,4]]
    assert len({x[2] for x in variants})==3
    assert k==keys(project(context_carry="both",latent_norm="off"),kind)
    assert k==keys(project(context_carry="invalid",latent_norm="invalid"),kind)


def test_first_reference_dependency_across_cut():
    p=project(latent_norm="mean_std")
    q=copy.deepcopy(p);q["segments"][0]["prompt"]="New normalization reference"
    assert changed(keys(p),keys(q))==[0,1,2,4]
    p["settings"]["latent_norm"]=q["settings"]["latent_norm"]="off"
    assert changed(keys(p),keys(q))==[0,1,2]


@pytest.mark.parametrize("n,mt",[(2,0.93),(4,0.96)])
def test_pi_schedule_identity(n,mt):
    base=project(piflow_steps=n)
    assert core.pass_params(base,0,"full")["piflow"]==[n,mt,0.6]
    explicit=project(piflow_steps=n,piflow_max_t=str(mt),piflow_final_scale="0.60")
    assert keys(base)==keys(explicit)
    invalid=project(piflow_steps=n,piflow_max_t=2,piflow_final_scale=-1)
    assert keys(base)==keys(invalid)
    for kw in ({"piflow_max_t":0.9},{"piflow_final_scale":0.75}):
        p=project(piflow_steps=n,**kw)
        assert changed(keys(base),keys(p))==list(range(5))
        assert keys(base,"draft")==keys(p,"draft")
    assert keys(project())==keys(project(piflow_max_t=0.9,piflow_final_scale=0.75))


def test_pi_mask_permission_key_is_scoped():
    p=project(piflow_steps=4,motion_masked_hold=True,lock_overlap=True)
    q=project(piflow_steps=4,motion_masked_hold=True,lock_overlap=True,pi_masked_hold=True)
    assert changed(keys(p),keys(q))==[1,2,4]
    assert keys(p,"draft")==keys(q,"draft")
    assert keys(project(piflow_steps=4))==keys(project(piflow_steps=4,pi_masked_hold=True))
    assert keys(project(motion_masked_hold=True,lock_overlap=True))==keys(project(motion_masked_hold=True,lock_overlap=True,pi_masked_hold=True))


def test_accel_cache_requested_effective_options():
    base=project(); disabled=project(accel={"sparse":False,"sparse_method":"sla","sparse_keep":30,"sparse_start":0.2})
    assert keys(base)==keys(disabled)
    assert accel.accel_sig(base["settings"])==accel.accel_sig(disabled["settings"])
    variants=[project(accel=a) for a in (
        {"sparse":True}, {"sparse":True,"sparse_method":"sla"},
        {"sparse":True,"sparse_keep":20}, {"sparse":True,"sparse_start":0.2},
        {"attention":"sage"},{"veda":True},{"spark":True})]
    assert len({accel.accel_sig(p["settings"]) for p in variants})==len(variants)
    for kind in ("full","draft","refine"):
        assert len({tuple(keys(p,kind)) for p in [base,*variants]})==len(variants)+1
    p=project(accel={"spark":True}); q=project(accel={"spark":True,"sparse":True,"sparse_method":"sla","veda":True})
    assert keys(p)==keys(q)
    assert accel.accel_sig(p["settings"])==accel.accel_sig(q["settings"])
    assert keys(project(accel={"spark":True,"spark_warmup":0.8}))==keys(p)


@pytest.mark.skipif(NODE is None, reason="Node.js missing")
def test_js_effective_settings_and_invalidation(tmp_path):
    cases=[{}, {"context_carry":"latent"},{"context_carry":"keyframe"},
        {"latent_norm":"mean_std"},{"latent_norm":"full_mean_std"},
        {"piflow_steps":4},{"piflow_steps":4,"piflow_max_t":0.9},
        {"piflow_steps":4,"piflow_final_scale":0.75},
        {"piflow_steps":4,"piflow_max_t":"0.960","piflow_final_scale":"0.60"},
        {"piflow_steps":4,"piflow_max_t":True,"piflow_final_scale":False},
        {"piflow_steps":4,"motion_masked_hold":True,"lock_overlap":True},
        {"piflow_steps":4,"motion_masked_hold":True,"lock_overlap":True,"pi_masked_hold":True},
        {"accel":{"sparse":True}},{"accel":{"sparse":True,"sparse_method":"sla"}},
        {"accel":{"sparse":True,"sparse_keep":20}},{"accel":{"sparse":True,"sparse_start":0.2}},
        {"accel":{"spark":True}},{"accel":{"spark":True,"sparse":True,"veda":True}},
        {"accel":{"sparse":False,"sparse_keep":20}}, {"context_carry":"bad","latent_norm":"bad"}]
    raw={"id":"cache_p0","segments":project()["segments"],"settings":{"seed":424242,"continuation_method":"overlap","lock_overlap":False,"overlap_blocks":1}}
    ps=[{**raw,"settings":{**raw["settings"],**c}} for c in cases]
    js=ROOT/"web/js/h3s_core.js"; script=tmp_path/"cache_p0.mjs"
    script.write_text("import * as C from "+json.dumps(js.as_uri())+";\n"+
        "const ps="+json.dumps(ps)+";console.log(JSON.stringify(ps.map(raw=>{const p=C.normalizeProject(raw),items=C.plan(p);return {settings:p.settings,accel:C.accelKey(p.settings),motion:items.map((_,i)=>C.motionKey(p,items,i,'full')),params:C.passParams(p,0,'full'),keys:['full','draft','refine'].map(k=>C.segmentSigs(p,k))}})));",encoding="utf8")
    r=subprocess.run([NODE,str(script)],capture_output=True,text=True,encoding="utf8",timeout=30)
    assert r.returncode==0,r.stderr
    rows=json.loads(r.stdout); py=[core.normalize_project(x) for x in ps]
    for row,p in zip(rows,py):
        for k in ("context_carry","latent_norm","piflow_steps","pi_masked_hold","piflow_max_t","piflow_final_scale"):
            assert row["settings"][k]==p["settings"][k],(k,row["settings"][k],p["settings"][k])
        assert row["accel"]==json.loads(json.dumps(accel.accel_key(p["settings"])))
        assert row["motion"]==[core.motion_key(p,core.plan(p),i,"full") for i in range(5)]
        assert row["params"]==core.pass_params(p,0,"full")
    # The browser uses a different hash, so compare equality/invalidations, not literal hash values.
    for j,kind in enumerate(("full","draft","refine")):
        pk=[keys(p,kind) for p in py]
        for a,b in [(0,1),(0,2),(0,3),(3,4),(5,6),(5,7),(5,8),(5,9),(10,11),(12,13),(12,14),(12,15),(16,17),(0,18),(0,19)]:
            assert changed(rows[a]["keys"][j],rows[b]["keys"][j])==changed(pk[a],pk[b]),(kind,a,b)


def test_full_norm_handover_preserves_master():
    import torch
    from h3s import h3s_gen as gen
    anchor = torch.arange(8, dtype=torch.float32)
    master = anchor * 3 + 20
    raw = master.clone()
    ref = gen.latent_reference_stats(anchor)
    out = gen.normalize_handover_latent(master, ref)
    assert torch.equal(master, raw)
    assert torch.allclose(out, anchor, atol=1e-5)
    assert gen.normalize_handover_latent(master, None) is master
