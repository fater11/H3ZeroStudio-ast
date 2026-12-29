import assert from "node:assert/strict";
import {installQuality} from "../web/js/h3s_quality.js";
import {installSeries} from "../web/js/h3s_series.js";

class Editor {}
installQuality(Editor,{C:{isFootage:()=>false},h:()=>{}});
installSeries(Editor,{C:{},h:()=>{},ICON:{}});
const e=new Editor();
e.root={};e.run={};
e.p={id:"p",settings:{},assets:[],segments:[
  {id:"s1",prompt:"previous",result:{video:"a.mp4",key:"k"},active_take:"t1"},
  {id:"s2",prompt:"next",link:"extend"}]};
e.seg=i=>e.p.segments[i];e.isStale=()=>false;
const t=e.storyAdaptTarget(1);
assert.equal(t.previous_key,"k");
assert.equal(e.storyAdaptCurrent(t),1);
e.p.segments[0].result.key="new";
assert.equal(e.storyAdaptCurrent(t),-1);
e.p.segments[0].result.key="k";
e.p.segments[1].locked=true;
assert.equal(e.storyAdaptTarget(1),null);
e.p.segments[1].locked=false;
e.p.segments[1].link="cut";
assert.equal(e.storyAdaptTarget(1),null);

e.srState={idea:"Story",plan:{beats:[{index:0,link:"cut",frames:124},{index:1,link:"extend",frames:124},{index:2,link:"cut",frames:124}]},
 director:{beats:[{index:0,goal:"one",handoff:"old"},{index:1,goal:"two",handoff:"next"},{index:2,goal:"three",handoff:"end"}]},written:{segments:[{prompt:"a"},{prompt:"b"},{prompt:"c"}]}};
e.srSaveDraft=()=>{};e.srRender=()=>{};e.toast=()=>{};
const answers=["locked event","locked handoff"];
globalThis.window={prompt:()=>answers.shift()};
e.srLockBeat(0);
assert.deepEqual(e.srLockedBeats().map(x=>x.goal),["locked event"]);
assert.deepEqual(e.srState.storyDirtyBeats,[0,1]);
assert.equal(e.srState.written.segments[0].prompt,"a"); // old draft not deleted
e.srUnlockBeat(0);assert.equal(e.srLockedBeats().length,0);
console.log("Story target guards and locked beat persistence: PASS");
