import assert from "node:assert/strict";
import * as C from "../web/js/h3s_core.js";
import {installModelTab} from "../web/js/h3s_modeltab.js";

const p = C.normalizeProject({
  id:"test", settings:{model_preset:"tiny", final_mode:"refine"},
  model_presets:{tiny:{id:"tiny", model:"base", loras:[{file:"fight",sm:.65,sc:.65}]}},
  segments:[{id:"s1",frames:39,prompt:"sparring"}],
});
const key = k => C.baseSigs(p,k)[0];
const first=key("draft"), last=key("refine");
const preset=()=>p.model_presets.tiny;
assert.equal(preset().kinetix_alpha,undefined);
assert.equal(preset().loras[0].sm2,undefined);
class Editor {}
const h = (tag,attrs,...kids) => ({tag,...attrs,children:kids.flat().filter(x=>x!=null),
  addEventListener(){},append(...nodes){this.children.push(...nodes);}});
installModelTab(Editor,{C,h});
const e = new Editor();
e._mp={files:{lora:["fight"]}};
const edit = fn => {fn(preset());p.model_presets.tiny=C.normalizePreset(preset());};
function inputs(){
  const ui=e.mpLoraStack(preset(),edit,new Set());
  const walk = el => [el,...(el?.children || []).flatMap(walk)];
  return walk(ui).filter(x=>x?.tag==="input");
}
function set(el,key,v){el[key]=v;el.onchange();}
const toggle=()=>inputs().filter(x=>x.type==="checkbox")[1];
set(toggle(),"checked",true);
assert.equal(preset().loras[0].sm2,.65);
assert.equal(key("refine"),last);
set(inputs().filter(x=>x.type==="number").at(-2),"valueAsNumber",.25);
assert.equal(preset().loras[0].sc2,.25);
assert.equal(key("draft"),first);
assert.notEqual(key("refine"),last);
set(inputs().filter(x=>x.type==="number").at(-2),"valueAsNumber",0);
assert.equal(preset().loras[0].sm2,0);
assert.equal(key("draft"),first);
assert.notEqual(key("refine"),last);
set(toggle(),"checked",false);
assert.equal(key("refine"),last);
set(inputs()[0],"checked",true);
assert.equal(preset().kinetix_alpha,.12);
assert.notEqual(key("draft"),first);
assert.deepEqual(C.normalizePreset(JSON.parse(JSON.stringify(preset()))),preset());
set(inputs()[0],"checked",false);
assert.equal(key("draft"),first);
console.log("KinetiX & LoRA pass UI: OK");
