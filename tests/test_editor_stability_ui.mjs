import assert from "node:assert/strict";
import { H3Editor, isTyping } from "../web/js/h3s_editor.js";
import { Studio } from "../web/js/v6/studio.js";

const field = {tagName:"TEXTAREA",classList:{contains:()=>false},closest:()=>null};
const ordinary = {tagName:"DIV",classList:{contains:()=>false},closest:()=>null};
const sink = {tagName:"INPUT",classList:{contains:k=>k==="h3l-sink"},closest:()=>null};
Object.defineProperty(globalThis,"document",{configurable:true,value:{activeElement:ordinary,querySelector:()=>null}});
const ev = (code,target=ordinary,extra={}) => ({
  key:code==="Space"?" ":code==="Escape"?"Escape":code.slice(-1).toLowerCase(),
  code,target,composedPath:()=>[target],preventDefault(){this.prevented=true;},
  stopPropagation(){this.stopped=true;},...extra
});
assert(isTyping(ev("KeyE",field)));
assert(!isTyping(ev("KeyE",sink)));
assert(isTyping(ev("KeyD",ordinary,{isComposing:true})));
assert(isTyping(ev("KeyD",ordinary,{composedPath:()=>[ordinary,field]})));
document.activeElement=field;
assert(isTyping(ev("KeyS",ordinary)));
document.activeElement=ordinary;

for(const Cls of [H3Editor,Studio]){
  const e=Object.create(Cls.prototype);
  e.root={contains:()=>true,querySelector:()=>null};
  e.$={};e.page="edit";e.tool="assets";e._qp=null;
  let toggles=0,extends_=0,split=0;
  e.togglePlay=()=>toggles++;e.extend=()=>extends_++;e.split=()=>split++;
  e.stopAllMedia=()=>{};e.stopPlayback=()=>{};
  e.isModern=()=>false;e.ctlKey=()=>false;e.markerKey=()=>false;
  for(const k of ["Space","KeyE","KeyS","KeyD","KeyR","Delete","Backspace"]){
    const event=ev(k,field);
    e.onKey(event);
    assert(!event.prevented,Cls.name+" must preserve native typing "+k);
  }
  assert.equal(toggles+extends_+split,0);
  document.activeElement=field;
  e.onKey(ev("Space",ordinary));
  document.activeElement=ordinary;
  assert.equal(toggles,0);
  e.onKey(ev("Space",ordinary,{repeat:true}));
  assert.equal(toggles,0);
  e.onKey(ev("Space"));
  assert.equal(toggles,1);
  e.onKey(ev("KeyE"));
  assert.equal(extends_,1);
  let editorFocused=0;
  e.pe={el:{contains:t=>t===field},view:{focus:()=>editorFocused++}};
  e.onKey(ev("Space",ordinary));
  assert.equal(toggles,1);
  e.onKey(ev("Space",field));
  assert.equal(toggles,1);
  e.pe=null;
  console.log(Cls.name,"typing/IME/prompt/Space/Extend PASS");
}
const st=Object.create(Studio.prototype);
st.root={contains:()=>true,querySelector:()=>null};st.$={};st.page="edit";st.tool="assets";
let closed=0,played=0;
st._qp={querySelector:()=>({paused:true,play:()=>{played++;return Promise.resolve()}})};
st.qpClose=()=>{closed++;st._qp=null;};
st.onKey(ev("Space",field));assert.equal(played,0);
st.onKey(ev("Escape"));assert.equal(closed,1);
console.log("Studio quick preview keyboard ownership PASS");

const m=Object.create(H3Editor.prototype);
let pauses=0,removed=0;
const media={pause:()=>pauses++,removeAttribute:()=>removed++,load:()=>{}};
m.stopPlayback=()=>pauses++;
m.root={querySelectorAll:()=>[media]};m._previewEl=media;m._previewId="preview";
m.audioStop=()=>pauses++;
m.viewer={want:true,d:{pause:()=>pauses++}};m.closeViewer=()=>{m.viewer=null};
m.ae={playing:true,$:{media}};m.closeAssetEditor=()=>{m.ae=null};
m.stopAllMedia(true);
assert.equal(m._previewEl,null);assert.equal(m.viewer,null);assert.equal(m.ae,null);
assert(pauses>=6);assert.equal(removed,1);
console.log("Central media cleanup PASS");
