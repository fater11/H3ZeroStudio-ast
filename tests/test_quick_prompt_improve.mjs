import assert from "node:assert/strict";
import * as C from "../web/js/h3s_core.js";
import { H3Editor } from "../web/js/h3s_editor.js";

const source='detailed_description:\n[Shot 1] <Picture 1> turns. <d>[Russian] Привет!</d>\n\noverall_soundscape:\nWind.\n\nnon_diegetic_music:\nN/A';
const improved=source.replace("turns.","turns slowly toward the camera.");
function make(){
  const e=Object.create(H3Editor.prototype);
  e.p=C.normalizeProject({id:"quick-test",settings:{prompt:"Winter street",continuity_ref:true},assistant:{cfg:{api_model:"test-model",ctx_neighbours:false}},assets:[{id:"a",name:"Actress",file:"a.png",category:"character",type:"input"}],segments:[{id:"a0",prompt:"Previous scene",frames:141},{id:"a1",prompt:source,refs:["a"],frames:141,link:"extend"},{id:"a2",prompt:"Next scene",frames:141}]});
  e.sel=0;e.root={};e.run={active:false};e.assetUrl=()=>"";e.items=()=>C.plan(e.p);
  e.toasts=[];e.toast=(...a)=>e.toasts.push(a);e.saved=0;e.flushSave=()=>e.saved++;
  e.mutations=0;e.mutate=fn=>{e.mutations++;fn(e.p);e.p=C.normalizeProject(e.p);};
  e.astScheduleUnload=()=>{};
  e._ast={uploads:[{token:"UNRELATED_UPLOAD"}]};
  return e;
}
let body, calls=0;
function response(events){
  return new Response(new ReadableStream({start(c){for(const x of events){const b=new TextEncoder().encode("data: "+JSON.stringify(x)+"\n\n");c.enqueue(b.slice(0,7));c.enqueue(b.slice(7));}c.close();}}));
}
function mock(events, before=()=>{}){
  globalThis.fetch=async (url,opts)=>{calls++;assert.equal(url,"/h3lab/llm/chat");body=JSON.parse(opts.body);before();return response(events);};
}
const token=text=>({kind:"token",text}), end={kind:"end"};
let e=make();
mock([token(improved),end]);
await e.quickImproveSegment(1);
assert.equal(e.seg(1).prompt,improved);
assert.equal(e.seg(0).prompt,"Previous scene");
assert.equal(e.seg(2).prompt,"Next scene");
assert.equal(e.mutations,1);assert.equal(e.saved,1);assert.equal(e._quickImprove,null);
assert.match(body.messages[1].content,/Previous scene/);assert.match(body.messages[1].content,/Next scene/);
assert.match(body.messages[1].content,/Winter street/);
assert.equal(body.attachments[0].token,"<Picture 1>");assert(!JSON.stringify(body.attachments).includes("UNRELATED_UPLOAD"));
for(const events of [[token(improved)],[token(""),end],[token(improved.replace("Привет!","Пока!")),end],[token(improved.replace("<Picture 1>","<Picture 99>")),end],[token(improved),{kind:"error",text:"server failure"}],[token(improved),{kind:"stats",text:{finish:"length"}},end]]){
  e=make();mock(events);await e.quickImproveSegment(1);assert.equal(e.seg(1).prompt,source);assert.equal(e.mutations,0);assert.equal(e._quickImprove,null);
}
e=make();mock([token(improved),end],()=>{e.seg(1).prompt="Manual edit";});
await e.quickImproveSegment(1);assert.equal(e.seg(1).prompt,"Manual edit");assert.equal(e.mutations,0);
e=make();mock([token(improved),end],()=>{e.p.id="other";});
await e.quickImproveSegment(1);assert.equal(e.seg(1).prompt,source);assert.equal(e.mutations,0);
e=make();mock([token(improved),end],()=>{e.sel=2;});
await e.quickImproveSegment(1);assert.equal(e.seg(1).prompt,improved);assert.equal(e.seg(2).prompt,"Next scene");
e=make();mock([token(improved),end],()=>{e.seg(1).freeze=true;});
await e.quickImproveSegment(1);assert.equal(e.seg(1).prompt,source);
e=make();mock([token(improved),end],()=>{e.p.segments.splice(1,1);});
await e.quickImproveSegment(1);assert.equal(e.seg(1).prompt,"Next scene");
e=make();let release;globalThis.fetch=()=>new Promise(r=>{release=r;calls++;});
const n=calls, pending=e.quickImproveSegment(1);await e.quickImproveSegment(1);assert.equal(calls,n+1);
release(response([token(improved),end]));await pending;assert.equal(e.seg(1).prompt,improved);
console.log("Quick prompt improvement: automatic save, context, validation, stream errors, project switch, deletion, freeze, selection and duplicate request: PASS");

e=make();
let tries=0;
globalThis.fetch=async (url,opts)=>{
  tries++;
  if(tries===1)return response([token(improved.replace("Привет!","Пока!")),end]);
  assert.match(JSON.parse(opts.body).messages[1].content,/REPAIR ATTEMPT/);
  return response([token(improved),end]);
};
await e.quickImproveSegment(1);
assert.equal(tries,2);assert.equal(e.seg(1).prompt,improved);assert.equal(e.mutations,1);
console.log("Bounded automatic repair: PASS");
