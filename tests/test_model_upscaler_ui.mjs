import assert from "node:assert/strict";
import * as C from "../web/js/h3s_core.js";
import { installPresets } from "../web/js/h3s_presets.js";
import { installSettings } from "../web/js/h3s_settings.js";

function h(tag, attrs, ...children) {
  const e={tag, ...attrs, children:children.flat(Infinity).filter(x=>x!=null), addEventListener(){}};
  if(tag==="select") {
    e.options=e.children;
    e.value=e.options.find(x=>x.selected)?.value ?? e.options[0]?.value;
  }
  return e;
}
const names=["h3_upscaler_lms_v0.1.safetensors","h3_upscaler_sharpness_2000steps_v0.1_fp32.safetensors","minimax_h3_latent_upscaler_3d_conv_v1_fp16.safetensors"];
const steppe="steppe_h3_video_259M_4step.safetensors";
const caps={learned:true,learned_models:names,experimental_models:[steppe,steppe+"::direct"]};
class Editor {
  constructor(scope="project",mode="") {
    this.p=C.normalizeProject({id:"test_model_upscaler",settings:{settings_scope:scope,final_mode:"refine",ultraframe_mode:mode,upscale_model:names[0]},segments:[{id:"s1",frames:124,prompt:"test"}]});
    this.opts={samplers:["euler"],upscale:caps};this.writes=[];this.globals=[];this.toasts=[];
    this.host={options:async()=>({samplers:["euler"],upscale:caps})};
  }
  mutate(fn) {fn(this.p);this.p=C.normalizeProject(this.p);this.writes.push(JSON.parse(JSON.stringify(this.p)));}
  upCaps(){return this.opts?.upscale || {};}
  toast(...a){this.toasts.push(a);}
}
installPresets(Editor,{C,h,ICON:{}});
installSettings(Editor,{C,h,ICON:{}});
Editor.prototype.globPut=function(v){this.globals.push(v);};
function select(ed){return ed.mpUpscalerBlock().children.find(e=>e.tag==="select");}
for(const scope of ["project","global"]){
  const ed=new Editor(scope);
  let sel=select(ed);
  assert.deepEqual(sel.options.map(o=>o.value),["",...names,steppe]);
  for(const name of [names[1],names[2],steppe,"",names[0]]){
    sel.value=name;sel.onchange();
    assert.equal(ed.p.settings.upscale_model,name);
    assert.equal(ed.writes.at(-1).settings.upscale_model,name);
    if(scope==="global")assert.equal(ed.globals.at(-1).upscale_model,name);
    sel=select(ed);assert.equal(sel.value,name);
  }
  assert.equal(ed.globals.length,scope==="global"?5:0);
}
const fixed=new Editor("project","3+1");
const locked=select(fixed);
assert.equal(locked.disabled,false);locked.value=names[1];locked.onchange();
assert.equal(fixed.p.settings.upscale_model,names[1]);assert.equal(fixed.writes.length,1);
assert.equal(select(fixed).value,names[1]);assert(!select(fixed).options.some(o=>o.value===steppe));
const ed=new Editor();ed.opts.upscale={learned:false,learned_models:[]};
assert.equal(select(ed).options.length,2);
assert.equal(await ed.mpRefreshUpscalers(),true);
assert.equal(select(ed).options.length,5);
ed.host.options=async()=>{throw new Error("offline");};
assert.equal(await ed.mpRefreshUpscalers(),false);
assert.equal(select(ed).options.length,5);
console.log("PASS model upscaler: selection, rerender, project/global persistence, refresh, UltraFrame unlocked, error handling");
