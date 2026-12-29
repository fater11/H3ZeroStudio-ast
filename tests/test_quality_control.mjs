import assert from "node:assert/strict";
import {installQuality,qualityText} from "../web/js/h3s_quality.js";
class Editor{}
installQuality(Editor,{C:{isFootage:()=>false},h:()=>{}});
function make(){
 const e=new Editor();
 e.p={id:"p",segments:[{id:"s",prompt:"<d>Привет</d>",result:{key:"a",video:{filename:"a.mp4"}}}],assistant:{cfg:{api_model:"test"}}};
 e.root={};e.run={active:false};e.seg=i=>e.p.segments[i];e.isStale=()=>false;
 e.projAutosave=async()=>{};e.toast=()=>{};e.qualityDialog=()=>{e.shown++};e.shown=0;
 e.host={call:async(path,b)=>{assert.equal(path,"/h3lab/quality/audit");assert.equal(b.key,"a");return {speech:{status:"matched"}};}};
 return e;
}
let e=make();await e.qualityOne(0);assert.equal(e.shown,1);
e=make();e.host.call=async()=>{e.p.segments[0].result.key="b";return {speech:{status:"matched"}};};
await e.qualityOne(0);assert.equal(e.shown,0);
e=make();e.isStale=()=>true;assert.equal(e.qualityTarget(0),null);
e=make();e.run.active=true;await e.qualityOne(0);assert.equal(e.shown,0);
e=make();let release;e.host.call=()=>new Promise(r=>release=r);
const pending=e.qualityOne(0);await Promise.resolve();await e.qualityOne(0);release({speech:{status:"matched"}});await pending;assert.equal(e.shown,1);
assert.match(qualityText({speech:{status:"review",wer:.5,issues:[{kind:"missing",expected:"привет",after:1,before:2}]}}),/пропуск/);
console.log("Quality control UI: target binding, stale result, duplicate lock, busy guard, report formatting PASS");
