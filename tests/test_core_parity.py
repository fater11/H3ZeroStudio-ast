"""Regression: JS editor and Python generator normalize the same project settings."""
import json
import shutil
import subprocess
from pathlib import Path
import pytest
from h3s import h3s_core as core

ROOT = Path(__file__).resolve().parents[1]
NODE = shutil.which("node")


@pytest.mark.skipif(NODE is None, reason="Node.js not installed")
@pytest.mark.parametrize("settings", [
    {},
    {"continuation_method":"lf_audio_tail","lock_overlap":False,"context_carry":"both","overlap_blocks":2},
    {
        "quality": "final", "final_mode": "refine", "refine_schedule_mode": "basic",
        "refine_denoise": 0.35, "refine_seed": 22, "draft_steps": 4,
        "upscale_gen": {"mode": "custom", "model": "detail.safetensors",
                        "loras": [{"file": "x.safetensors", "sm": 0.8, "sc": 1}]},
        "swap_expand": 24, "swap_feather": 6, "swap_fill_holes": True,
        "accel": {"attention": "kitchen", "veda": True, "veda_predictor": "veda_bf16"},
        "memsave": {"mode": "auto", "chunks": 3, "threshold": 2048},
    },
    {"piflow_steps": 4, "piflow_reencode_overlap": True, "piflow_lora4": "pi_h3_4step_dwd_adapter_int8_convrot.safetensors",
     "high_sigma_schedule": "karras7", "res_mode": "custom", "width": 768, "height": 1344},
    {"upscale_gen": {"mode": "custom", "model": "detail.safetensors",
                     "lora": "legacy.safetensors", "lora_strength": 0.75}},
])
def test_normalized_settings_mirror_each_other(settings, tmp_path):
    project = {"id": "parity", "settings": settings, "segments": [{"id": "s", "frames": 124}]}
    py_settings = core.normalize_project(project)["settings"]
    js = ROOT / "web" / "js" / "h3s_core.js"
    script = tmp_path / "check.mjs"
    script.write_text(
        "import {normalizeProject} from " + json.dumps(js.as_uri()) + ";\n"
        "const project=" + json.dumps(project, ensure_ascii=False) + ";\n"
        "console.log(JSON.stringify(normalizeProject(project).settings));\n",
        encoding="utf-8")
    result = subprocess.run([NODE, str(script)], capture_output=True,
                            text=True, encoding="utf-8", timeout=20)
    assert result.returncode == 0, result.stderr
    assert py_settings == json.loads(result.stdout), (
        "The Lab UI and backend must agree on normalized generation settings")


@pytest.mark.skipif(NODE is None, reason="Node.js not installed")
def test_manual_reference_order_round_trip_and_cache_signature(tmp_path):
    project={"id":"ref_order_parity","assets":[
        {"id":"loc","category":"location","file":"loc.png"},
        {"id":"hero","category":"character","file":"hero.png"},
        {"id":"other","category":"other","file":"other.png"}],
        "segments":[{"id":"s","frames":124,"refs":["loc","hero","other"],
                     "prompt":"Use <Picture 1> exactly.", "refs_manual_order":True}]}
    py=core.normalize_project(project)
    assert py["segments"][0]["refs_manual_order"] is True
    assert [a["id"] for a in core.ordered_refs(py,py["segments"][0])]==["loc","hero","other"]
    js=ROOT/"web"/"js"/"h3s_core.js"
    script=tmp_path/"ref_order.mjs"
    script.write_text("import * as C from "+json.dumps(js.as_uri())+";\n"
      +"const p=C.normalizeProject("+json.dumps(project)+");\n"
      +"const first=C.segmentSigs(p)[0]; const ids=C.orderedRefs(p,p.segments[0]).map(a=>a.id);"
      +"p.segments[0].refs_manual_order=false; const second=C.segmentSigs(p)[0];"
      +"console.log(JSON.stringify({ids,changed:first!==second,prompt:p.segments[0].prompt}));",encoding="utf8")
    result=subprocess.run([NODE,str(script)],capture_output=True,text=True,encoding="utf8",timeout=20)
    assert result.returncode==0,result.stderr
    value=json.loads(result.stdout)
    assert value=={"ids":["loc","hero","other"],"changed":True,"prompt":"Use <Picture 1> exactly."}
    py["segments"][0]["refs_manual_order"]=False
    assert [a["id"] for a in core.ordered_refs(py,py["segments"][0])]==["hero","loc","other"]


@pytest.mark.skipif(NODE is None, reason="Node.js not installed")
def test_voice_bindings_prompt_parity(tmp_path):
    p={"id":"voices","assets":[{"id":"a","category":"audio","file":"a.wav"},{"id":"b","category":"audio","file":"b.wav"}],
       "segments":[{"id":"s","frames":124,"refs":["b","a"],"voice_bindings":{"a":"Anna","b":"Boris"},
                    "prompt":"Anna and Boris take turns."}]}
    py=core.normalize_project(p)
    js=ROOT/"web"/"js"/"h3s_core.js"
    script=tmp_path/"voice_parity.mjs"
    script.write_text("import * as C from "+json.dumps(js.as_uri())+";\n"
      +"const p=C.normalizeProject("+json.dumps(p)+");"
      +"console.log(JSON.stringify({prompt:C.composePrompt(p,0),bindings:p.segments[0].voice_bindings}));",encoding="utf8")
    result=subprocess.run([NODE,str(script)],capture_output=True,text=True,encoding="utf8",timeout=20)
    assert result.returncode==0,result.stderr
    value=json.loads(result.stdout)
    assert value["prompt"]==core.compose_prompt(py,0)
    assert value["bindings"]==py["segments"][0]["voice_bindings"]


@pytest.mark.skipif(NODE is None, reason="Node.js not installed")
def test_deno_settings_and_grain_js_python_parity(tmp_path):
    p={"id":"deno-parity","settings":{"final_mode":"luna","high_mode":"tiled","tile_width":767,"tile_height":511,
        "tile_overlap_x":900,"tile_overlap_y":63,"unload_text_encoder":True},
        "segments":[{"id":"s","frames":124,"prompt":"A scene."}],
        "run":{"operation":"assemble","export_film_grain":{"enabled":True,"amount":7,"seed":10,"temporal_mode":"fixed"}}}
    py=core.normalize_project(p)
    js=ROOT/"web"/"js"/"h3s_core.js"
    script=tmp_path/"deno_parity.mjs"
    script.write_text("import * as C from "+json.dumps(js.as_uri())+";\n"
      +"const p=C.normalizeProject("+json.dumps(p)+"); const tiled=C.segmentSigs(p)[0];"
      +"p.settings.high_mode='clean';const clean=C.segmentSigs(p)[0];"
      +"p.settings.high_mode='split';const split=C.segmentSigs(p)[0];"
      +"console.log(JSON.stringify({s:p.settings,run:p.run,distinct:new Set([split,clean,tiled]).size}));",encoding="utf8")
    result=subprocess.run([NODE,str(script)],capture_output=True,text=True,encoding="utf8",timeout=20)
    assert result.returncode==0,result.stderr
    val=json.loads(result.stdout)
    assert val["distinct"]==3
    for k in ("tile_width","tile_height","tile_overlap_x","tile_overlap_y","unload_text_encoder"):
        assert val["s"][k]==py["settings"][k]
    assert val["run"]["export_film_grain"]==py["run"]["export_film_grain"]


@pytest.mark.skipif(NODE is None, reason="Node.js not installed")
def test_motion_options_plan_and_cache_js_parity(tmp_path):
    p={"id":"motion-parity","settings":{"final_mode":"refine","motion_drop":True,"motion_masked_hold":True,
        "motion_decode_context":1,"motion_sparse_after":24,"motion_disk_decode":True,"chain_tiled":True,"motion_tile_vram":16},
       "segments":[{"id":"a","frames":124,"prompt":"Walk","link":"cut"},
                   {"id":"b","frames":124,"prompt":"Continue","link":"extend"},
                   {"id":"c","frames":124,"prompt":"New scene","link":"cut"}]}
    py=core.normalize_project(p);items=core.plan(py)
    js=ROOT/"web"/"js"/"h3s_core.js";script=tmp_path/"motion.mjs"
    script.write_text("import * as C from "+json.dumps(js.as_uri())+";\n"
      +"const p=C.normalizeProject("+json.dumps(p)+");const items=C.plan(p);"
      +"const keys=items.map((_,i)=>C.motionKey(p,items,i,'draft'));"
      +"const a=C.segmentSigs(p,'draft');p.settings.chain_tiled=false;const b=C.segmentSigs(p,'draft');"
      +"console.log(JSON.stringify({keys,tiles:C.motionTiles(p.settings),same:JSON.stringify(a)===JSON.stringify(b)}));",encoding="utf8")
    result=subprocess.run([NODE,str(script)],capture_output=True,text=True,encoding="utf8",timeout=20)
    assert result.returncode==0,result.stderr
    val=json.loads(result.stdout)
    assert val["keys"]==[core.motion_key(py,items,i,"draft") for i in range(len(items))]
    assert val["tiles"]==list(core.motion_tiles(py["settings"]))
    assert val["same"]

@pytest.mark.skipif(NODE is None, reason="Node.js not installed")
def test_retired_geiru_migration_and_veda_cache_parity(tmp_path):
    from h3s import h3s_accel as accel
    base={"id":"retired-geiru","settings":{"continuation_method":"lf_protected","final_mode":"refine","accel":{"attention":"kitchen","veda":True}},
        "segments":[{"id":"a","frames":124},{"id":"b","frames":141,"link":"extend"}]}
    import copy
    legacy=copy.deepcopy(base)
    legacy["settings"].update(geiru_anchor=True,geiru_balance=20,geiru_noise=.8,geiru_late_step=2,
                              geiru_veda_policy="draft_5",geiru_window=124,motion_drop=True)
    p=core.normalize_project(legacy);q=core.normalize_project(base)
    assert p["settings"]==q["settings"]
    assert p["settings"]["accel"]["veda"] is True
    assert not any(k.startswith("geiru_") for k in p["settings"])
    assert p["settings"]["motion_drop"] is False
    assert accel.accel_sig(p["settings"])==accel.accel_sig(q["settings"])
    assert core.scene_palette_strength(p["settings"])==1.
    for kind in ("full","draft","refine"):
        assert core.segment_keys(p,kind=kind)==core.segment_keys(q,kind=kind)
    js=ROOT/"web"/"js"/"h3s_core.js";script=tmp_path/"migration.mjs"
    script.write_text("import * as C from "+json.dumps(js.as_uri())+";\n"
      +"const p=C.normalizeProject("+json.dumps(legacy)+"); const q=C.normalizeProject("+json.dumps(base)+");"
      +"console.log(JSON.stringify({settings:p.settings,same:JSON.stringify(p.settings)===JSON.stringify(q.settings),keys:['full','draft','refine'].map(k=>JSON.stringify(C.segmentSigs(p,k))===JSON.stringify(C.segmentSigs(q,k)))}));",encoding="utf-8")
    result=subprocess.run([NODE,str(script)],capture_output=True,text=True,encoding="utf-8",timeout=20)
    assert result.returncode==0,result.stderr
    val=json.loads(result.stdout)
    assert val["settings"]==p["settings"] and val["same"] and all(val["keys"])
