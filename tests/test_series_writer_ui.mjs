import assert from "node:assert/strict";
import { installSeries } from "../web/js/h3s_series.js";

class MockEditor {}
installSeries(MockEditor, { C: {}, h: () => {}, ICON: {} });

const editor = new MockEditor();
editor.p = { assistant: { cfg: {} }, assets: [] };
editor.srState = {
  plan: { beats: [
    { index: 0, link: "cut" },
    { index: 1, link: "extend" },
    { index: 2, link: "cut" },
    { index: 3, link: "extend" },
  ] },
  written: { segments: [], title: "", logline: "" },
  idea: "A dancer performs three distinct street-dance phrases.",
  style: "Natural daylight.", sound: "City traffic.", extra: "",
  refIds: [], cardIds: [], cardSnaps: [],
};
editor.srNotes = () => [];
editor.srSong = () => null;
const requests = [];
editor.host = { call: async (url, body) => {
  assert.equal(url, "/h3lab/series/write");
  requests.push(body);
  return { used: "llm", written: { segments: [{ index: body.only, prompt: "action " + body.only }] } };
} };

for (let i = 0; i < 4; i++) await editor.srWriteOne(i, true);
assert.deepEqual(requests.map((r) => r.previous_prompt), ["", "action 0", "", "action 2"]);
assert.deepEqual(requests.map((r) => r.only), [0, 1, 2, 3]);
assert.deepEqual(editor.srState.written.segments.map((s) => s.prompt),
  ["action 0", "action 1", "action 2", "action 3"]);

// Rewriting a following scene must use the most recent approved predecessor.
editor.srState.written.segments[2].prompt = "edited scene 2";
await editor.srWriteOne(3, true);
assert.equal(requests.at(-1).previous_prompt, "edited scene 2");

console.log("Series writer UI: previous prompt only for extend and latest edits: PASS");


const storage=new Map();
Object.defineProperty(globalThis,"sessionStorage",{configurable:true,value:{getItem:k=>storage.get(k)||null,setItem:(k,v)=>storage.set(k,v),removeItem:k=>storage.delete(k)}});
editor.p.id="test-project";
let starts=0, polls=0, ids=[];
const networkError=()=>Object.assign(new Error("temporary disconnect"),{transport:true});
editor.host={
  call:async(url,body)=>{
    starts++;ids.push(body.request_id);
    if(starts===1)throw networkError();
    return {job_id:body.request_id,state:"running"};
  },
  get:async(url,params)=>{
    polls++;
    if(polls===1)throw networkError();
    return {job_id:params.id,state:"done",result:{used:"llm",written:{segments:[{index:0,prompt:"recovered prompt"}]}}};
  }
};
await editor.srWriteOne(0,true);
assert.equal(starts,2);
assert.equal(ids[0],ids[1]);
assert.equal(editor.srState.written.segments[0].prompt,"recovered prompt");
assert.equal(editor.srLoadDraft().written.segments[0].prompt,"recovered prompt");
assert.equal(editor.srState.writerPending,undefined);
assert(![...storage.values()].some(v=>v.includes("api_key")));
console.log("Series writer: transport recovery, same job ID, session draft: PASS");


const conn={api_base:"http://localhost:1234/v1",api_model:"test-model",api_key:"dummy-test-key"};
Object.defineProperty(globalThis,"localStorage",{configurable:true,value:{getItem:k=>k==="h3ls.ast.conn"?JSON.stringify(conn):null}});
editor.p.assistant={cfg:{}};
editor.host={call:async(url,body)=>{
  assert.equal(body.api_model,"test-model");
  assert.equal(body.api_base,conn.api_base);
  assert.equal(body.api_key,conn.api_key);
  assert.equal(body.language,"auto");
  return {used:"llm",written:{segments:[{index:body.only,prompt:"configured prompt"}]}};
}};
await editor.srWriteOne(0,true);
assert.equal(editor.srState.written.segments[0].prompt,"configured prompt");
console.log("Series writer: remembered assistant connection: PASS");


editor.srState.plan=null;
editor.srState.lyrics="draft without a plan";
editor.srSaveDraft();
assert.equal(editor.srLoadDraft().lyrics,"draft without a plan");
assert.equal(editor.srLoadDraft().plan,null);
const oldPlan={beats:[{index:0,link:"cut",frames:100},{index:1,link:"extend",frames:100,seam:{safe:true}},{index:2,link:"cut",frames:100}]};
const changed=JSON.parse(JSON.stringify(oldPlan));
changed.beats[1].seam.safe=false;
const reused=editor.srReusePrompts(oldPlan,changed,{segments:[{prompt:"old1"},{prompt:"old2"},{prompt:"old3"}]});
assert.deepEqual(reused.segments,[null,null,{prompt:"old3"}]);
console.log("Series writer: pre-plan draft and selective seam invalidation: PASS");


editor.srState={...editor.srState,plan:oldPlan,written:{segments:[]},useLlm:true,writerProfile:"film",writeStop:false};
editor.srStatus=()=>{};
let directorCalls=0;
const bible={bible:"Woman in yellow coat.",beats:oldPlan.beats.map((b,i)=>({index:i,goal:"event "+i,handoff:"state "+i}))};
const cfg={api_model:"test-model"};
editor.host={call:async(url,body)=>{
  if(body.writer_mode==="director"){directorCalls++;return {director:bible};}
  assert.deepEqual(body.director,bible);
  assert.equal(body.profile,"film");
  if(body.only===1)assert.equal(body.scene_state.hands,"Right hand relaxed");
  return {used:"llm",written:{segments:[{index:body.only,prompt:"compiled "+body.only,scene_state:{hands:"Right hand relaxed"},writer_metrics:{attempts:1,seconds:1,errors:[],warnings:[]}}]}};
}};
await editor.srEnsureDirector(editor.srState,cfg);
await editor.srEnsureDirector(editor.srState,cfg);
assert.equal(directorCalls,1);
await editor.srWriteOne(0,true,editor.srState,cfg);
await editor.srWriteOne(1,true,editor.srState,cfg);
assert.equal(editor.srState.written.segments[0].writer_metrics.model,"test-model");
assert.equal(editor.srLoadDraft().director.bible,bible.bible);
console.log("Director plan cache, state handoff and metrics: PASS");

// Failed director retains validated rows; next attempt requests only missing work.
editor.srState.director=null;
editor.srState.directorKey=null;
editor.srState.written={segments:[]};
editor.srState.directorPartial=null;
editor.srState.directorPartialKey=null;
let resumeIds=[];
const partial={bible:bible.bible,beats:[bible.beats[0]]};
editor.host={
  call:async(url,body)=>{
    resumeIds.push(body.request_id);
    if(resumeIds.length===1){
      assert.equal(body.director_resume,undefined);
      return {job_id:body.request_id,state:"error",error:"provider timeout",progress:{accepted:1,total:3,attempt:1,checkpoint:partial}};
    }
    assert.deepEqual(body.director_resume,partial);
    return {job_id:body.request_id,state:"done",result:{director:bible}};
  },
  get:async()=>{throw new Error("unexpected poll");}
};
assert.equal(await editor.srEnsureDirector(editor.srState,cfg),false);
assert.deepEqual(editor.srLoadDraft().directorPartial,partial);
assert.equal(editor.srState.writerPending,undefined);
assert.equal(await editor.srEnsureDirector(editor.srState,cfg),true);
assert.notEqual(resumeIds[0],resumeIds[1]);
assert.deepEqual(editor.srState.director,bible);
assert.equal(editor.srLoadDraft().directorPartial,null);
console.log("Director checkpoint persisted on failure and resumed: PASS");



editor.srState={...editor.srState,plan:{beats:[{index:0,link:"cut"},{index:1,link:"extend"},{index:2,link:"cut"},{index:3,link:"extend"}]},written:{segments:[]},writerContext:null,planContext:null,writeBusy:false,writeStop:false,writerFailures:{}};
editor.srEnsureDirector=async()=>{};
editor.srRender=()=>{};
editor.toast=()=>{};
const attempted=[];
editor.srWriteOneSafe=async(k,st)=>{
  attempted.push(k);
  if(k===0)throw new Error("invalid action");
  st.written.segments[k]={index:k,prompt:"valid "+k};
};
await editor.srWrite();
assert.deepEqual(attempted,[0,2,3]);
assert.equal(editor.srState.written.segments[1],undefined);
assert.equal(editor.srState.written.segments[3].prompt,"valid 3");
assert.equal(editor.srState.writerFailures[0].cycles,1);
console.log("Failed clip blocks only dependent continuations: PASS");


const {normalizeProject}=await import("../web/js/h3s_core.js");
const fixed=normalizeProject({settings:{piflow_steps:4,pi_scene_ref:true,continuity_ref:true}});
assert.equal(fixed.settings.pi_scene_ref,true);
assert.equal(fixed.settings.continuity_ref,false);
class RefEditor {}
installSeries(RefEditor,{C:{normalizeProject},h:()=>{},ICON:{}});
const refEditor=new RefEditor();
refEditor.p={settings:{piflow_steps:4,pi_scene_ref:true,continuity_ref:false,continuation_method:"overlap",lock_overlap:false,piflow_reencode_overlap:true},assets:[]};
refEditor.srState={plan:{overlap_blocks:1,beats:[{frames:56,link:"cut"},{frames:56,link:"extend"}]},cardIds:[],cardSnaps:{},refIds:[]};
const refProject=refEditor.srReferenceProject();
assert.equal(refProject.settings.pi_scene_ref,true);
assert.equal(refProject.settings.continuity_ref,false);
assert.equal(refProject.settings.lock_overlap,false);
assert.equal(refProject.settings.piflow_reencode_overlap,true);
console.log("Series preserves fixed PI4 Scene Ref: PASS");


// Face protection defaults off; enabling it changes writer and plan identity.
{
  const faceEditor=new MockEditor();
  faceEditor.p={assets:[]};
  faceEditor.srState={idea:"Singer",refIds:[],cardIds:[],cardSnaps:{},useLlm:true};
  faceEditor.srSong=()=>({asset:"song",seconds:20});
  const context=faceEditor.srPromptContext();
  assert.equal(faceEditor.srPayload().protect_seam_face,false);
  faceEditor.srState.protectSeamFace=false;
  assert.equal(faceEditor.srPayload().protect_seam_face,false);
  assert.equal(faceEditor.srPromptContext(),context);
  faceEditor.srState.protectSeamFace=true;
  assert.equal(faceEditor.srPayload().protect_seam_face,true);
  assert.notEqual(faceEditor.srPromptContext(),context);
}
