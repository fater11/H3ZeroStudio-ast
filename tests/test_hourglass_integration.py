"""Hourglass is stage-local, opt-in and fails closed."""
import pytest
import json
import shutil
import subprocess
from pathlib import Path
from h3s import h3s_accel as a

PRED = a.HOURGLASS_REF2VA_PREDICTOR
CAPS = {"kitchen": True, "hourglass": True, "veda": True, "veda_predictors": [PRED]}
S = {"accel": {"hourglass": True, "veda": True}}

def test_opt_in_and_cache_identity():
    assert not a.normalize_accel({})["hourglass"]
    assert a.accel_key({}) == ()
    assert a.accel_key({"accel": {"hourglass_audio": 0}}) == ()
    assert a.normalize_accel(S["accel"])["veda_predictor"] == PRED
    assert a.accel_key(S)[-1] == ("hourglass_v2", 2)
    assert a.accel_key({"accel": {**S["accel"], "hourglass_audio": 0}})[-1] == ("hourglass_v2", 0)

def test_conflicts():
    assert a.validate_hourglass(S, CAPS, width=768, height=512, cfg=1)["hourglass"]
    for s in ({**S, "piflow_steps": 4}, {**S, "final_mode": "luna"},
              {"accel": {**S["accel"], "attention": "pytorch"}},
              {"accel": {**S["accel"], "forecastcache": True}},
              {"accel": {**S["accel"], "veda_predictor": "t2va"}}):
        with pytest.raises(ValueError):
            a.validate_hourglass(s, CAPS)
    with pytest.raises(ValueError):
        a.validate_hourglass(S, CAPS, width=960, height=544, cfg=1)
    with pytest.raises(ValueError):
        a.validate_hourglass(S, CAPS, cfg=3)
    with pytest.raises(ValueError):
        a.validate_hourglass(S, {**CAPS, "kitchen": False})
    with pytest.raises(RuntimeError):
        a.validate_hourglass(S, {**CAPS, "hourglass": False})

def test_stack_order_and_fresh_stage(monkeypatch):
    calls=[]
    class Model:
        def clone(self):
            return Model()
        def set_model_optimized_attention(self, fn):
            calls.append("Kitchen")
    class Node:
        def patch(self, model, **kw):
            calls.append(kw)
            return (model.clone(),)
    def veda(model, config):
        calls.append("VEDA")
        return model.clone()
    monkeypatch.setattr(a,"capabilities",lambda:CAPS)
    monkeypatch.setattr(a,"_pick_attention_fn",lambda *args:(object(),"kitchen"))
    monkeypatch.setattr(a,"_apply_veda",veda)
    monkeypatch.setattr(a,"_hourglass_class",lambda:Node)
    original=Model()
    m=a.apply(original,S)
    d=a.apply_hourglass_stage(m,S,"draft",768,512,1)
    r=a.apply_hourglass_stage(m,S,"refine",1536,1024,1)
    assert calls[:2]==["Kitchen","VEDA"] and d is not r and d is not m and r is not m
    # Studio refines with a combined A/V mask, and continuation may require
    # its exact prefix LockWrapper. Neither can be passed to Hourglass.
    before=len(calls)
    assert a.apply_hourglass_stage(m,S,"refine",1536,1024,1,masked=True) is m
    assert a.apply_hourglass_stage(m,S,"draft",768,512,1,masked=True) is m
    auto={"accel":{**S["accel"], "hourglass_auto":True}}
    assert a.apply_hourglass_stage(m,auto,"draft",960,544,1) is m
    assert a.apply_hourglass_stage(m,auto,"draft",768,512,3) is m
    assert len(calls)==before
    assert calls[2]==calls[3]
    assert calls[2]["preserve_audio"]==2 and calls[2]["first_blocks"]==6 and calls[2]["last_blocks"]==14
    assert calls[2]["adaptive_percent"]==16 and calls[2]["hierarchical"]
    monkeypatch.setattr(a,"_pick_attention_fn",lambda *args:(object(),"pytorch"))
    with pytest.raises(RuntimeError):
        a.apply(original,S)

@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js absent")
def test_js_key_and_tile_suggestion(tmp_path):
    module=(Path(__file__).resolve().parents[1]/"web/js/h3s_core.js").as_uri()
    script=tmp_path/"hg.mjs"
    script.write_text("import * as C from "+json.dumps(module)+";\n"
        "const s="+json.dumps(S)+";\n"
        "const c=C.suggestVedaCanvas({res_mode:'custom',width:1536,height:1024,draft_scale:.5,final_mode:'refine'});\n"
        "console.log(JSON.stringify({key:C.accelKey(s),empty:C.accelKey({}),canvas:c}));",encoding="utf-8")
    out=json.loads(subprocess.check_output([shutil.which("node"),str(script)],text=True))
    assert out["key"]==json.loads(json.dumps(a.accel_key(S)))
    assert not out["empty"]
    assert out["canvas"]=={"width":1536,"height":1024,"draft_scale":.5,"draftWidth":768,"draftHeight":512}

def test_auto_new_profile():
    from h3s import h3s_core as core
    st = core.normalize_project({"settings": {"res_mode": "custom", "width": 1536,
        "height": 1024, "final_mode": "refine", "draft_scale": .5, "cfg": 1,
        "accel": {"hourglass_auto": True}}})["settings"]
    assert st["accel"]["veda"] and st["accel"]["hourglass"]
    assert st["accel"]["hourglass_audio"] == 2
    assert a.accel_key(st)[-1] == ("hourglass_v2", 2)
    for v in ({"width": 960, "height": 544}, {"cfg": 3, "draft_cfg": 0}):
        profile = a.resolve_auto_profile({**st, **v})
        assert profile["veda"] and not profile["hourglass"] and profile["hourglass_auto"]
    profile = a.resolve_auto_profile({**st, "piflow_steps": 4})
    assert not profile["veda"] and not profile["hourglass"]
    for caps, veda in (({**CAPS, "hourglass": False}, True), ({**CAPS, "veda": False}, False)):
        profile = a.resolve_auto_profile(st, caps)
        assert profile["veda"] == veda and not profile["hourglass"] and not profile["hourglass_auto"]
    with pytest.raises(RuntimeError):
        a.resolve_auto_profile(st, {**CAPS, "kitchen": False})
    assert not core.normalize_project({"settings":{"accel":{}}})["settings"]["accel"]["hourglass_auto"]


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js absent")
def test_js_auto_default_and_parity(tmp_path):
    module=(Path(__file__).resolve().parents[1]/"web/js/h3s_core.js").as_uri()
    script=tmp_path/"hg_auto.mjs"
    s={"res_mode":"custom","width":1536,"height":1024,"draft_scale":.5,"final_mode":"refine",
       "cfg":1,"accel":{"attention":"kitchen"}}
    script.write_text("import * as C from "+json.dumps(module)+";\n"
        "const s="+json.dumps(s)+", caps="+json.dumps(CAPS)+";\n"
        "const a=C.newProjectAcceleration(s,caps), b=C.newProjectAcceleration({...s,width:960,height:544},caps);"
        "console.log(JSON.stringify({a,b,key:C.accelKey({...s,...a}),"
        "bad:C.newProjectAcceleration({...s,piflow_steps:4},caps),"
        "missing:C.newProjectAcceleration(s,{})}));",encoding="utf-8")
    out=json.loads(subprocess.check_output([shutil.which("node"),str(script)],text=True))
    assert out["a"]["settings_scope"]=="project" and out["a"]["accel"]["hourglass"]
    assert out["b"]["settings_scope"]=="project" and out["b"]["accel"]["veda"] and not out["b"]["accel"]["hourglass"]
    assert out["bad"]["settings_scope"]=="global" and not out["bad"]["accel"]["hourglass_auto"]
    assert out["missing"]["settings_scope"]=="global" and not out["missing"]["accel"]["hourglass_auto"]
    assert out["key"]==json.loads(json.dumps(a.accel_key({**s, **out["a"]})))
