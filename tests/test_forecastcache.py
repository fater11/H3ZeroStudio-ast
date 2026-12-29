"""ForecastCache stage isolation and Python/JS cache identity, without GPU work."""
import json
import shutil
import subprocess
from pathlib import Path
import pytest
from h3s import h3s_accel as accel
from h3s import h3s_core as core

def test_defaults_and_identity():
    off = {"accel": {}}
    on = {"accel": {"forecastcache": True}}
    assert not accel.normalize_accel(None)["forecastcache"]
    assert accel.accel_key(off) == ()
    assert accel.accel_key(on) == (("forecastcache_v1", .15, 1, "low"),)
    assert accel.accel_key({"accel":{"forecast_threshold": .25}}) == ()
    assert accel.accel_key({"accel":{"forecastcache":True,"forecast_threshold": .25}}) != accel.accel_key(on)
    a = accel.normalize_accel({"forecast_threshold": 4, "forecast_max_skip": 9, "forecast_scope": "wrong"})
    assert (a["forecast_threshold"],a["forecast_max_skip"],a["forecast_scope"]) == (.3,2,"low")
    assert core.normalize_project({"settings":on})["settings"]["accel"]["forecastcache"]

def test_stage_isolated_and_native_delegate(monkeypatch):
    from types import SimpleNamespace
    calls=[]
    class Patched:
        def set_model_optimized_attention(self,fn): self.fn=fn
    patched=Patched()
    kitchen=lambda *args:None
    class Node:
        @staticmethod
        def execute(model, **kwargs):
            calls.append((model,kwargs))
            return (patched,)
    monkeypatch.setattr(accel, "_forecast_class", lambda: Node)
    monkeypatch.setattr(accel, "_kitchen_ok", lambda: True)
    monkeypatch.setattr(accel, "_attn_mod", lambda:SimpleNamespace(get_attention_function=lambda name, default:kitchen if name=="comfy_kitchen_int8" else default))
    low={"accel":{"forecastcache":True}}
    assert accel.apply_forecast("base",low,"draft",8) is patched
    assert accel.apply_forecast("base",low,"luna_low",8) is patched
    for stage in ("refine","luna_high","single","upscale"):
        assert accel.apply_forecast("base",low,stage,8)=="base"
    assert len(calls)==2
    assert calls[0][1] == dict(reuse_threshold=.15,start_percent=.15,end_percent=.9,max_skip=1)
    single={"accel":{"forecastcache":True,"forecast_scope":"single"}}
    assert accel.apply_forecast("base",single,"single",20) is patched
    assert accel.apply_forecast("base",single,"draft",8)=="base"
    assert accel.apply_forecast("base",{"accel":{}},"draft",8)=="base"

def test_conflict_guard(monkeypatch):
    monkeypatch.setattr(accel, "_kitchen_ok", lambda: True)
    for k in ("teacache","veda","spark","sparse","compile"):
        with pytest.raises(ValueError,match=k):
            accel.apply_forecast("base",{"accel":{"forecastcache":True,k:True}},"draft",8)
    with pytest.raises(ValueError,match="Kitchen"):
        accel.apply_forecast("base",{"accel":{"forecastcache":True,"attention":"pytorch"}},"draft",8)
    with pytest.raises(ValueError,match="four"):
        accel.apply_forecast("base",{"accel":{"forecastcache":True}},"draft",3)
    class Extern:
        model_options={"transformer_options":{"easycache":object()}}
    with pytest.raises(ValueError,match="externally"):
        accel.apply_forecast(Extern(),{"accel":{"forecastcache":True}},"draft",8)
    monkeypatch.setattr(accel,"_forecast_class",lambda:None)
    with pytest.raises(RuntimeError,match="unavailable"):
        accel.apply_forecast("base",{"accel":{"forecastcache":True}},"draft",8)

@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js unavailable")
def test_forecast_python_js_identity(tmp_path):
    js=Path(__file__).resolve().parents[1]/"web/js/h3s_core.js"
    settings={"accel":{"forecastcache":True,"forecast_threshold":.2,"forecast_max_skip":2,"forecast_scope":"single"}}
    script=tmp_path/"forecast.mjs"
    script.write_text("import * as C from "+json.dumps(js.as_uri())+";\n"
      +"const s="+json.dumps(settings)+";\n"
      +"console.log(JSON.stringify({a:C.normalizeAccel(s.accel),k:C.accelKey(s)}));",encoding="utf-8")
    proc=subprocess.run(["node",str(script)],capture_output=True,text=True,encoding="utf-8",timeout=20)
    assert proc.returncode==0,proc.stderr
    got=json.loads(proc.stdout)
    assert got["a"] == accel.normalize_accel(settings["accel"])
    assert got["k"] == [list(k) for k in accel.accel_key(settings)]
